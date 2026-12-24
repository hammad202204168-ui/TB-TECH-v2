"""Job queue with two interchangeable back ends.

* Redis (REDIS_URL set): lists + a delayed sorted set, a processing list so a crashed worker's job is re-queued, retries with exponential backoff, a dead-letter list.
  Run any number of workers:  python -m tbscreen.worker
* No Redis: the durable SQLite `jobs` table and its worker thread (see jobs.py) - nothing extra to install.

Handlers are the same in both modes (jobs.HANDLERS: kind -> function(payload) -> optional JSON-able result).
Job status can be polled with status(job_id)."""
import json, os, time, uuid
from . import kv, jobs, obs

MAX_ATTEMPTS = 5; VISIBILITY_S = 600; JOB_TTL = 7 * 86400
Q_READY, Q_DELAYED, Q_PROC, Q_DEAD = "tb:q:ready", "tb:q:delayed", "tb:q:processing", "tb:q:dead"


def _jk(job_id): return f"tb:job:{job_id}"


def enqueue(kind, payload, delay=0):
    """Queue a job. Returns its id ('r-<hex>' for Redis, 's-<n>' for SQLite)."""
    c = kv.redis()
    if c is not None:
        try:
            jid = uuid.uuid4().hex; now = time.time()
            c.hset(_jk(jid), mapping=dict(kind=kind, payload=json.dumps(payload), status="pending", attempts=0, created=now, result="", error="")); c.expire(_jk(jid), JOB_TTL)
            c.zadd(Q_DELAYED, {jid: now + delay}) if delay else c.lpush(Q_READY, jid)
            obs.count("jobs_enqueued", kind=kind, backend="redis"); return "r-" + jid
        except Exception as e: kv._down(e)
    jid = jobs.enqueue(kind, payload, delay); obs.count("jobs_enqueued", kind=kind, backend="sqlite"); return f"s-{jid}"


def status(job_id):
    """dict(status, kind, attempts, result, error) or None."""
    if job_id.startswith("r-"):
        c = kv.redis()
        if c is None: return None
        try: h = c.hgetall(_jk(job_id[2:]))
        except Exception as e: kv._down(e); return None
        if not h: return None
        return dict(id=job_id, status=h["status"], kind=h["kind"], attempts=int(h["attempts"]), result=json.loads(h["result"]) if h.get("result") else None, error=h.get("error") or None)
    if job_id.startswith("s-") and job_id[2:].isdigit():
        from . import db
        r = db.conn().execute("SELECT id,kind,status,attempts,result,last_error FROM jobs WHERE id=?", (int(job_id[2:]),)).fetchone()
        if not r: return None
        return dict(id=job_id, status={"pending": "pending", "running": "running", "done": "done", "failed": "failed"}[r["status"]], kind=r["kind"], attempts=r["attempts"], result=json.loads(r["result"]) if r["result"] else None, error=r["last_error"])
    return None


def stats():
    c = kv.redis()
    if c is None: return dict(backend="sqlite", **jobs.stats())
    try: return dict(backend="redis", pending=c.llen(Q_READY) + c.zcard(Q_DELAYED), running=c.llen(Q_PROC), dead=c.llen(Q_DEAD))
    except Exception as e: kv._down(e); return dict(backend="sqlite", **jobs.stats())


# ---- Redis worker -----------------------------------------------------------------------------------------------------------
def _promote(c, now):
    for jid in c.zrangebyscore(Q_DELAYED, "-inf", now, start=0, num=100):
        if c.zrem(Q_DELAYED, jid): c.lpush(Q_READY, jid)               # ZREM returns 1 for only one worker, so a delayed job is promoted once


def reap(c=None, now=None):
    """Put back jobs that a crashed worker left in the processing list for longer than VISIBILITY_S. Returns how many."""
    c = c or kv.redis(); now = now or time.time(); n = 0
    if c is None: return 0
    for jid in c.lrange(Q_PROC, 0, -1):
        started = float(c.hget(_jk(jid), "started") or 0)
        if now - started > VISIBILITY_S and c.lrem(Q_PROC, 1, jid): c.hset(_jk(jid), "status", "pending"); c.lpush(Q_READY, jid); n += 1
    return n


def run_once(block_s=1):
    """Take one job and run it. Returns True if a job was processed (success or failure), False if the queue was empty."""
    c = kv.redis()
    if c is None: return False
    try:
        _promote(c, time.time()); jid = c.blmove(Q_READY, Q_PROC, block_s, "RIGHT", "LEFT") if block_s else c.lmove(Q_READY, Q_PROC, "RIGHT", "LEFT")
        if not jid: return False
        h = c.hgetall(_jk(jid))
        if not h: c.lrem(Q_PROC, 1, jid); return True                   # expired record
        att = int(h["attempts"]) + 1; c.hset(_jk(jid), mapping=dict(status="running", attempts=att, started=time.time())); t0 = time.perf_counter()
        try:
            fn = jobs.handler(h["kind"]); res = fn(json.loads(h["payload"]))
            c.hset(_jk(jid), mapping=dict(status="done", result=json.dumps(res, default=str)[:20000] if res is not None else "", error="")); obs.count("jobs", kind=h["kind"], result="done")
        except Exception as e:
            msg = (str(e) if isinstance(e, (RuntimeError, ValueError)) else type(e).__name__)[:200]
            if att >= MAX_ATTEMPTS: c.hset(_jk(jid), mapping=dict(status="failed", error=msg)); c.lpush(Q_DEAD, jid); obs.count("jobs", kind=h["kind"], result="failed")
            else: c.hset(_jk(jid), mapping=dict(status="pending", error=msg)); c.zadd(Q_DELAYED, {jid: time.time() + min(900, 5 * 2 ** att)}); obs.count("jobs", kind=h["kind"], result="retry")
            obs.log("job_error", job=jid, kind=h["kind"], attempt=att, error=type(e).__name__)
        finally: c.lrem(Q_PROC, 1, jid); obs.observe("JOB", h["kind"], 200, time.perf_counter() - t0)
        return True
    except Exception as e:
        kv._down(e); return False


def run_forever(stop, block_s=2):
    """Worker loop used by `python -m tbscreen.worker` and by the in-process worker thread when Redis is configured."""
    last_reap = 0.0
    while not stop.is_set():
        if kv.redis() is None: stop.wait(2); jobs.run_pending(); continue
        if time.time() - last_reap > 60:
            last_reap = time.time()
            try: reap()
            except Exception as e: kv._down(e)
        if not run_once(block_s): stop.wait(0.2)

"""Durable job queue in the same SQLite file (jobs table) with a small worker thread: webhook delivery with retries (outbox pattern), scheduled backups, log clean-up.
A visit is saved first; the webhook job is written in the same database, so a crash or a down receiver never loses an event or blocks the clinic."""
import hashlib, hmac, ipaddress, json, os, socket, threading, time, urllib.parse, urllib.request, datetime as dt
from . import db, store, backup, analytics, obs

MAX_ATTEMPTS = 6; _stop = threading.Event(); _thread = None; HANDLERS = {}


def handler(kind):
    """The function for a job kind. The knowledge-base and bulk-screening handlers register themselves when kb_jobs is imported, which happens here on first need (API, worker or tests alike)."""
    if kind not in HANDLERS: from . import kb_jobs  # noqa: F401
    return HANDLERS[kind]


def now(): return dt.datetime.now().isoformat(timespec="seconds")


def enqueue(kind, payload, delay=0):
    with db.conn() as c:
        return c.execute("INSERT INTO jobs(kind,payload,run_at,created) VALUES(?,?,?,?)", (kind, json.dumps(payload), (dt.datetime.now() + dt.timedelta(seconds=delay)).isoformat(timespec="seconds"), now())).lastrowid


def _claim():
    c = db.conn(); t = now()
    with c:
        c.execute("UPDATE jobs SET status='pending' WHERE status='running' AND run_at<?", ((dt.datetime.now() - dt.timedelta(minutes=10)).isoformat(timespec="seconds"),))   # a crashed worker's job is retried
        r = c.execute("UPDATE jobs SET status='running', attempts=attempts+1, run_at=? WHERE id=(SELECT id FROM jobs WHERE status='pending' AND run_at<=? ORDER BY id LIMIT 1) RETURNING id,kind,payload,attempts", (t, t)).fetchone()
    return dict(r) if r else None


def run_pending(limit=20):
    """Run due jobs now (the worker calls this every few seconds; tests call it directly). Returns how many ran."""
    n = 0
    while n < limit:
        j = _claim()
        if not j: break
        n += 1; c = db.conn()
        try:
            res = handler(j["kind"])(json.loads(j["payload"]))
            with c: c.execute("UPDATE jobs SET status='done', last_error=NULL, result=? WHERE id=?", (json.dumps(res, default=str)[:20000] if res is not None else None, j["id"]))
            obs.count("jobs", kind=j["kind"], result="done")
        except Exception as e:
            final = j["attempts"] >= MAX_ATTEMPTS
            with c: c.execute("UPDATE jobs SET status=?, run_at=?, last_error=? WHERE id=?", ("failed" if final else "pending", (dt.datetime.now() + dt.timedelta(seconds=min(3600, 30 * 2 ** j["attempts"]))).isoformat(timespec="seconds"), (str(e) if isinstance(e, (RuntimeError, ValueError)) else type(e).__name__ + (f" {e.code}" if hasattr(e, "code") else ""))[:120], j["id"]))
            obs.count("jobs", kind=j["kind"], result="failed" if final else "retry"); obs.log("job_error", job=j["id"], kind=j["kind"], attempt=j["attempts"], error=type(e).__name__)
    return n


def stats():
    c = db.conn(); out = {r[0]: r[1] for r in c.execute("SELECT status, COUNT(*) FROM jobs GROUP BY status")}
    return dict(pending=out.get("pending", 0), running=out.get("running", 0), done=out.get("done", 0), failed=out.get("failed", 0))


def recent(limit=30): return [dict(r) for r in db.conn().execute("SELECT id,kind,status,attempts,run_at,created,last_error FROM jobs ORDER BY id DESC LIMIT ?", (limit,))]


# ---- webhook (outbox) -------------------------------------------------------------------------------------------------------
def webhook_url():
    r = db.conn().execute("SELECT value FROM settings WHERE key='webhook_url'").fetchone()
    return (json.loads(r[0]) if r else "") or os.environ.get("TBSCREEN_WEBHOOK_URL", "")


def set_webhook(url):
    url = (url or "").strip()
    if url: check_url(url, resolve=False)
    with db.conn() as c: c.execute("INSERT INTO settings(key,value) VALUES('webhook_url',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (json.dumps(url),))
    store.log_audit("webhook_set" if url else "webhook_cleared", urllib.parse.urlsplit(url).hostname or "" if url else "")


def check_url(url, resolve=True):
    """https only (http only with TBSCREEN_WEBHOOK_ALLOW_PRIVATE=1, for a receiver inside the clinic network). Every address the host resolves to must be public:
    loopback, private, link-local, CGNAT, reserved and multicast ranges are refused, so the app cannot be aimed at internal services or cloud metadata."""
    u = urllib.parse.urlsplit(url); allow = os.environ.get("TBSCREEN_WEBHOOK_ALLOW_PRIVATE") == "1"
    if u.scheme not in (("http", "https") if allow else ("https",)) or not u.hostname or u.username or u.password: raise ValueError("webhook_url_invalid")
    if allow: return
    try: addrs = {a[4][0] for a in socket.getaddrinfo(u.hostname, u.port or 443)} if resolve else set()
    except OSError: raise ValueError("webhook_host_unresolved")
    if not resolve:
        try: addrs = {str(ipaddress.ip_address(u.hostname))}
        except ValueError: addrs = set()
    for a in addrs:
        if not ipaddress.ip_address(a.split("%")[0]).is_global: raise ValueError("webhook_private_address")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k): return None                     # a redirect could point at an internal address after the check


def _webhook(p):
    url = webhook_url()
    if not url: return                                                     # webhook removed since the event was queued: nothing to do
    check_url(url); body = json.dumps(p, sort_keys=True).encode(); h = {"Content-Type": "application/json", "User-Agent": "TBTech-webhook/2", "X-TBTech-Event": p.get("event", "")}
    sec = os.environ.get("TBSCREEN_WEBHOOK_SECRET", "")
    if sec: h["X-TBTech-Signature"] = "sha256=" + hmac.new(sec.encode(), body, hashlib.sha256).hexdigest()
    with urllib.request.build_opener(_NoRedirect).open(urllib.request.Request(url, data=body, headers=h, method="POST"), timeout=8) as r:
        if not 200 <= r.status < 300: raise RuntimeError(f"http_{r.status}")


def notify_visit(visit_id, report_no, overall, mode):
    """Queue 'visit.saved' (no names, numbers or reference codes) when a webhook is configured. Only Intermediate and Higher results by default (TBSCREEN_WEBHOOK_ALL=1 for all)."""
    if not webhook_url(): return None
    if overall == "Lower" and os.environ.get("TBSCREEN_WEBHOOK_ALL") != "1": return None
    return enqueue("webhook", dict(event="visit.saved", visit_id=visit_id, report_no=report_no, overall=overall, mode=mode, ts=now()))


def _backup(_p): backup.make()
def _cleanup(_p):
    analytics.purge()
    with db.conn() as c: c.execute("DELETE FROM idempotency WHERE created<?", ((dt.datetime.now() - dt.timedelta(days=1)).isoformat(timespec="seconds"),)); c.execute("DELETE FROM jobs WHERE status='done' AND created<?", ((dt.datetime.now() - dt.timedelta(days=14)).isoformat(timespec="seconds"),))
HANDLERS.update(webhook=_webhook, backup=_backup, cleanup=_cleanup)


# ---- worker ------------------------------------------------------------------------------------------------------------------
def _every_hours(): 
    try: return float(os.environ.get("BACKUP_EVERY_HOURS", "24"))
    except ValueError: return 24.0


def _loop():
    last_sched = 0.0
    from . import queueing, kv
    while not _stop.wait(2.0 if kv.redis() is None else 0.0):
        try:
            if kv.redis() is not None and os.environ.get("TBSCREEN_WORKER") != "external":
                while queueing.run_once(0): pass                           # Redis jobs; with TBSCREEN_WORKER=external dedicated workers do this instead
                _stop.wait(0.5)
            run_pending()
            if time.time() - last_sched > 300:                              # every 5 minutes: is a backup due? is clean-up due?
                last_sched = time.time(); h = _every_hours(); a = backup.age_hours()
                if h > 0 and (a is None or a >= h) and not db.conn().execute("SELECT 1 FROM jobs WHERE kind='backup' AND status IN ('pending','running')").fetchone(): enqueue("backup", {})
                if not db.conn().execute("SELECT 1 FROM jobs WHERE kind='cleanup' AND created>?", ((dt.datetime.now() - dt.timedelta(hours=24)).isoformat(timespec="seconds"),)).fetchone(): enqueue("cleanup", {})
        except Exception as e: obs.log("worker_error", error=type(e).__name__)


def start():
    global _thread
    if _thread and _thread.is_alive(): return
    _stop.clear(); _thread = threading.Thread(target=_loop, name="tbtech-worker", daemon=True); _thread.start()


def stop():
    _stop.set()
    if _thread: _thread.join(timeout=5)

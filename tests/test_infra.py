"""Shared infrastructure: key-value layer (memory and real Redis), cache, distributed rate limit, queue (Redis and SQLite) with retries, dead letters and crash recovery."""
import os, sys, time, json, threading
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); os.environ.setdefault("TBSCREEN_DB", str(ROOT / "tests" / "_infra.db"))
from tbscreen import kv, ratelimit, queueing, jobs, db, obs


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.delenv("REDIS_URL", raising=False); kv.reset_for_tests(); ratelimit.reset()
    with db.conn() as c: c.execute("DELETE FROM jobs")
    jobs.HANDLERS.pop("t_ok", None); jobs.HANDLERS.pop("t_fail", None)
    yield


# ---- key-value --------------------------------------------------------------------------------------------------------------
def test_memory_backend_ttl_and_counter(monkeypatch):
    assert kv.backend() == "memory"
    kv.set("a", "1", ttl=1); assert kv.get("a") == "1"; kv.set_json("j", {"x": [1, 2]}); assert kv.get_json("j") == {"x": [1, 2]}
    assert [kv.incr_window("w", 60)[0] for _ in range(3)] == [1, 2, 3]
    time.sleep(1.1); assert kv.get("a") is None; kv.delete("j"); assert kv.get_json("j") is None


def test_cached_counts_hit_and_miss():
    calls = []
    f = lambda: calls.append(1) or {"v": 42}
    assert kv.cached("t", 30, f, "k") == {"v": 42} and kv.cached("t", 30, f, "k") == {"v": 42} and len(calls) == 1
    out = obs.render(); assert 'tbtech_cache_total{ns="t",result="hit"} 1' in out and 'tbtech_cache_total{ns="t",result="miss"} 1' in out
    kv.cached("t", 30, f, "other"); assert len(calls) == 2


def test_redis_backend_roundtrip_and_shared_state(with_redis):
    assert kv.backend() == "redis" and kv.status()["backend"] == "redis"
    kv.set("shared", "yes", ttl=30); kv.reset_for_tests(); os.environ["REDIS_URL"] = with_redis      # a second "process" (fresh client) sees the same data
    assert kv.get("shared") == "yes"
    assert kv.incr_window("c", 60)[0] == 1 and kv.incr_window("c", 60)[0] == 2


def test_redis_down_falls_back_to_memory_and_recovers(monkeypatch):
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:1/0"); kv.reset_for_tests()       # nothing listens on port 1
    assert kv.backend() == "memory"; kv.set("k", "v"); assert kv.get("k") == "v"       # the app keeps working
    assert kv.status()["configured"] is True and kv.status()["backend"] == "memory"


# ---- rate limit -------------------------------------------------------------------------------------------------------------
def test_rate_limit_memory(monkeypatch):
    monkeypatch.setenv("TBSCREEN_RATE", "60")      # bucket of 20, refill 1/s
    res = [ratelimit.check("1.1.1.1", "screen")[0] for _ in range(25)]
    assert res[:20] == [True] * 20 and not any(res[20:]) and ratelimit.check("2.2.2.2", "screen")[0]


def test_rate_limit_is_shared_through_redis(with_redis, monkeypatch):
    monkeypatch.setenv("TBSCREEN_RATE", "60")
    first = [ratelimit.check("9.9.9.9", "screen")[0] for _ in range(12)]
    ratelimit._b.clear(); ratelimit._sha = None                                              # a different replica has an empty local state ...
    second = [ratelimit.check("9.9.9.9", "screen")[0] for _ in range(12)]
    assert all(first) and second[:8] == [True] * 8 and not any(second[8:])                    # ... but the limit (20) is global
    ok, wait = ratelimit.check("9.9.9.9", "screen"); assert not ok and wait >= 1


def test_groups_for_assistant_and_login():
    assert ratelimit.group_of("POST", "/api/assistant/chat") == "ai" and ratelimit.group_of("POST", "/api/auth/login") == "auth" and ratelimit.group_of("GET", "/api/assistant/status") is None
    os.environ["TBSCREEN_RATE"] = "600"; assert ratelimit._rate("auth") == 20 and ratelimit._rate("ai") == 30 and ratelimit._rate("screen") == 600


# ---- queue ------------------------------------------------------------------------------------------------------------------
def test_queue_sqlite_fallback_runs_and_stores_result():
    jobs.HANDLERS["t_ok"] = lambda p: {"double": p["n"] * 2}
    jid = queueing.enqueue("t_ok", {"n": 21}); assert jid.startswith("s-") and queueing.status(jid)["status"] == "pending"
    assert jobs.run_pending() == 1; s = queueing.status(jid); assert s["status"] == "done" and s["result"] == {"double": 42}
    assert queueing.status("s-999999") is None and queueing.status("junk") is None


def test_queue_redis_success_result_and_status(with_redis):
    jobs.HANDLERS["t_ok"] = lambda p: {"echo": p["x"]}
    jid = queueing.enqueue("t_ok", {"x": "hi"}); assert jid.startswith("r-") and queueing.stats()["backend"] == "redis" and queueing.stats()["pending"] == 1
    assert queueing.run_once(0) is True; s = queueing.status(jid); assert s["status"] == "done" and s["result"] == {"echo": "hi"} and s["attempts"] == 1
    assert queueing.run_once(0) is False and queueing.stats()["pending"] == 0


def test_queue_redis_retry_backoff_then_dead_letter(with_redis, monkeypatch):
    n = []
    def boom(p): n.append(1); raise RuntimeError("receiver down")
    jobs.HANDLERS["t_fail"] = boom; jid = queueing.enqueue("t_fail", {}); r = kv.redis()
    for attempt in range(1, queueing.MAX_ATTEMPTS + 1):
        assert queueing.run_once(0) is True; s = queueing.status(jid)
        if attempt < queueing.MAX_ATTEMPTS:
            assert s["status"] == "pending" and s["error"] == "receiver down" and r.zcard(queueing.Q_DELAYED) == 1
            r.zadd(queueing.Q_DELAYED, {jid[2:]: time.time() - 1})                             # fast-forward the back-off
    assert queueing.status(jid)["status"] == "failed" and len(n) == queueing.MAX_ATTEMPTS and r.llen(queueing.Q_DEAD) == 1 and queueing.stats()["dead"] == 1


def test_queue_redis_delayed_job_waits(with_redis):
    jobs.HANDLERS["t_ok"] = lambda p: None; jid = queueing.enqueue("t_ok", {}, delay=3600)
    assert queueing.run_once(0) is False and queueing.status(jid)["status"] == "pending"
    kv.redis().zadd(queueing.Q_DELAYED, {jid[2:]: time.time() - 1}); assert queueing.run_once(0) is True and queueing.status(jid)["status"] == "done"


def test_queue_redis_crashed_worker_job_is_recovered(with_redis):
    jobs.HANDLERS["t_ok"] = lambda p: "ok"; jid = queueing.enqueue("t_ok", {}); r = kv.redis()
    r.lmove(queueing.Q_READY, queueing.Q_PROC, "RIGHT", "LEFT"); r.hset(queueing._jk(jid[2:]), mapping=dict(status="running", started=time.time() - 3600))   # worker took it and died
    assert queueing.run_once(0) is False and queueing.reap() == 1 and queueing.run_once(0) is True and queueing.status(jid)["status"] == "done"


def test_two_workers_never_run_the_same_job_twice(with_redis):
    seen = []; lock = threading.Lock()
    def h(p):
        with lock: seen.append(p["i"])
    jobs.HANDLERS["t_ok"] = h
    for i in range(60): queueing.enqueue("t_ok", {"i": i})
    stop = threading.Event()
    def work():
        while not stop.is_set():
            if not queueing.run_once(0): time.sleep(0.01)
    ts = [threading.Thread(target=work) for _ in range(4)]; [t.start() for t in ts]
    t0 = time.time()
    while len(seen) < 60 and time.time() - t0 < 20: time.sleep(0.05)
    stop.set(); [t.join() for t in ts]
    assert sorted(seen) == list(range(60))


def test_enqueue_survives_redis_outage(monkeypatch):
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:1/0"); kv.reset_for_tests(); jobs.HANDLERS["t_ok"] = lambda p: 1
    jid = queueing.enqueue("t_ok", {}); assert jid.startswith("s-") and jobs.run_pending() == 1

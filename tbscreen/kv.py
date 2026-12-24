"""Shared key-value layer used for caching, rate limiting, assistant sessions and the job queue.

With REDIS_URL set the data lives in Redis, so several API replicas and workers see the same cache, limits and sessions.
Without it (or if Redis is down) everything falls back to this process's memory, so a single-machine install keeps working with no extra software.
A Redis outage never takes the app down: calls fail open to memory and the connection is retried every few seconds."""
import json, os, threading, time, hashlib
from . import obs

_lock = threading.Lock(); _mem = {}; _cli = None; _next_try = 0.0; _last_err = ""
RETRY_S = 5.0


def _url(): return os.environ.get("REDIS_URL", "").strip()


def redis():
    """A connected redis client, or None (not configured / unreachable right now)."""
    global _cli, _next_try, _last_err
    url = _url()
    if not url: return None
    if _cli is not None: return _cli
    if time.monotonic() < _next_try: return None
    try:
        import redis as _r
        c = _r.Redis.from_url(url, decode_responses=True, socket_timeout=2, socket_connect_timeout=2, health_check_interval=30); c.ping(); _cli = c; _last_err = ""; obs.log("redis_connected")
    except Exception as e:
        _last_err = type(e).__name__; _next_try = time.monotonic() + RETRY_S; obs.log("redis_unavailable", error=_last_err); return None
    return _cli


def _down(e):
    global _cli, _next_try, _last_err
    _cli = None; _next_try = time.monotonic() + RETRY_S; _last_err = type(e).__name__; obs.count("redis_errors"); obs.log("redis_error", error=_last_err)


def backend(): return "redis" if redis() is not None else "memory"


def status():
    c = redis()
    if c is None: return dict(backend="memory", configured=bool(_url()), error=_last_err or None)
    try: return dict(backend="redis", configured=True, error=None, **{k: v for k, v in c.info("server").items() if k in ("redis_version", "uptime_in_seconds")}, used_memory=c.info("memory").get("used_memory_human"))
    except Exception as e: _down(e); return dict(backend="memory", configured=True, error=_last_err)


def reset_for_tests():
    global _cli, _next_try
    with _lock: _mem.clear()
    _cli = None; _next_try = 0.0


def _purge(now):
    if len(_mem) > 20000:
        for k in [k for k, (_, exp) in _mem.items() if exp and exp < now]: _mem.pop(k, None)
        if len(_mem) > 50000: _mem.clear()


def get(key):
    c = redis()
    if c is not None:
        try: return c.get(key)
        except Exception as e: _down(e)
    now = time.time()
    with _lock:
        v = _mem.get(key)
        if not v: return None
        if v[1] and v[1] < now: _mem.pop(key, None); return None
        return v[0]


def set(key, value, ttl=None):
    c = redis()
    if c is not None:
        try: c.set(key, value, ex=int(ttl) if ttl else None); return
        except Exception as e: _down(e)
    now = time.time()
    with _lock: _purge(now); _mem[key] = (value, now + ttl if ttl else 0)


def delete(*keys):
    c = redis()
    if c is not None:
        try: c.delete(*keys); return
        except Exception as e: _down(e)
    with _lock:
        for k in keys: _mem.pop(k, None)


def get_json(key):
    v = get(key)
    try: return json.loads(v) if v is not None else None
    except ValueError: return None


def set_json(key, value, ttl=None): set(key, json.dumps(value, separators=(",", ":"), default=str), ttl)


def incr_window(key, window_s):
    """Fixed-window counter. Returns (count_in_window, seconds_left)."""
    c = redis()
    if c is not None:
        try:
            p = c.pipeline(); p.incr(key); p.ttl(key); n, ttl = p.execute()
            if ttl < 0: c.expire(key, int(window_s)); ttl = int(window_s)
            return int(n), int(ttl)
        except Exception as e: _down(e)
    now = time.time()
    with _lock:
        _purge(now); v = _mem.get(key)
        if not v or (v[1] and v[1] < now): _mem[key] = ("1", now + window_s); return 1, int(window_s)
        n = int(v[0]) + 1; _mem[key] = (str(n), v[1]); return n, max(1, int(v[1] - now))


def digest(*parts):
    h = hashlib.sha256()
    for p in parts: h.update(str(p).encode("utf-8", "replace")); h.update(b"\x1f")
    return h.hexdigest()[:32]


def cached(namespace, ttl, fn, *key_parts):
    """Return fn() cached for ttl seconds under (namespace, key_parts). Counts hits and misses for /api/metrics. Only JSON-serialisable results."""
    key = f"tb:c:{namespace}:{digest(*key_parts)}"; v = get_json(key)
    if v is not None: obs.count("cache", ns=namespace, result="hit"); return v
    obs.count("cache", ns=namespace, result="miss"); v = fn(); set_json(key, v, ttl); return v

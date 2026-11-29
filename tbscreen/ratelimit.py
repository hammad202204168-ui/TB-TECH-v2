"""Token-bucket rate limiter per client address and endpoint group. In memory (one process); put a reverse proxy in front for several processes.
TBSCREEN_RATE = requests per minute for screening endpoints (default 600, 0 = off). Share-link pages get a stricter limit so tokens cannot be guessed quickly.
The client address is the socket peer; X-Forwarded-For is used only when TBSCREEN_TRUST_PROXY=1 (set it when a trusted proxy is in front)."""
import os, threading, time

_lock = threading.Lock(); _b = {}


def _rate(group):
    try: base = int(os.environ.get("TBSCREEN_RATE", "600"))
    except ValueError: base = 600
    if base <= 0: return 0
    return max(10, base // 10) if group == "public" else base


def client_ip(request):
    if os.environ.get("TBSCREEN_TRUST_PROXY") == "1":
        xf = [x.strip() for x in request.headers.get("x-forwarded-for", "").split(",") if x.strip()]
        try: hops = max(1, int(os.environ.get("TBSCREEN_PROXY_HOPS", "1")))
        except ValueError: hops = 1
        if xf: return xf[-min(hops, len(xf))][:64]                      # the entry written by OUR proxy, never the client-supplied leftmost one
    return (request.client.host if request.client else "unknown")


def group_of(method, path):
    if path.startswith("/v/") or path.startswith("/api/qr/"): return "public"
    if method == "POST" and path in ("/api/screen", "/api/whatif", "/api/extract", "/api/report", "/api/validate"): return "screen"
    return None


def check(ip, group, now=None):
    """(allowed, retry_after_seconds)."""
    per_min = _rate(group)
    if not per_min: return True, 0
    now = time.monotonic() if now is None else now; cap = max(20.0, per_min / 6.0); rate = per_min / 60.0; k = (ip, group)
    with _lock:
        if len(_b) > 20000:
            for kk in [kk for kk, (t, _) in _b.items() if now - t > 600]: _b.pop(kk, None)
            if len(_b) > 50000: _b.clear()                                # hard cap: spoofed addresses cannot grow memory or CPU without limit
        tok, last = _b.get(k, (cap, now)); tok = min(cap, tok + (now - last) * rate)
        if tok >= 1: _b[k] = (tok - 1, now); return True, 0
        _b[k] = (tok, now); return False, max(1, int((1 - tok) / rate) + 1)


_fails = {}


def _auth_limit():
    try: return int(os.environ.get("TBSCREEN_AUTH_FAILS", "20"))
    except ValueError: return 20


def auth_failed(ip, now=None):
    now = time.monotonic() if now is None else now
    with _lock:
        if len(_fails) > 20000: _fails.clear()
        n, t0 = _fails.get(ip, (0, now)); _fails[ip] = (1, now) if now - t0 > 300 else (n + 1, t0)


def auth_blocked(ip, now=None):
    """True after TBSCREEN_AUTH_FAILS (default 20, 0 = off) wrong PINs from one address inside 5 minutes."""
    lim = _auth_limit(); now = time.monotonic() if now is None else now
    if lim <= 0: return False
    with _lock: n, t0 = _fails.get(ip, (0, now)); return n >= lim and now - t0 <= 300


def reset():
    with _lock: _b.clear(); _fails.clear()

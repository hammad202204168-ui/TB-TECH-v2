"""Observability: JSON access log with a request id, Prometheus metrics, health facts. Logs never contain query strings, bodies, names, numbers or reference codes."""
import json, logging, re, sys, threading, time, uuid, datetime as dt

_log = logging.getLogger("tbtech")
if not _log.handlers:
    class _Err(logging.StreamHandler):                 # writes to whatever sys.stderr is now (service managers and tests may swap it)
        def __init__(self): super().__init__(); self.stream = None
        def emit(self, record): self.stream = sys.stderr; super().emit(record)
    h = _Err(); h.setFormatter(logging.Formatter("%(message)s")); _log.addHandler(h); _log.setLevel(logging.INFO); _log.propagate = False
_lock = threading.Lock(); _req = {}; _hist = {}; _count = {}; START = time.time()
BUCKETS = (0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10)
RID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


def log(event, **kw): _log.info(json.dumps(dict(ts=dt.datetime.now().isoformat(timespec="milliseconds"), event=event, **kw), default=str))


def rid_for(header):
    return header if header and RID.match(header) else uuid.uuid4().hex[:16]


def observe(method, route, status, seconds):
    with _lock:
        k = (method, route, str(status)); _req[k] = _req.get(k, 0) + 1
        hs = _hist.setdefault((method, route), [[0] * (len(BUCKETS) + 1), 0.0, 0])
        for i, b in enumerate(BUCKETS):
            if seconds <= b: hs[0][i] += 1
        hs[0][-1] += 1; hs[1] += seconds; hs[2] += 1


def count(name, **labels):
    with _lock: k = (name, tuple(sorted(labels.items()))); _count[k] = _count.get(k, 0) + 1


def render(extra=None):
    out = ["# HELP tbtech_http_requests_total HTTP requests", "# TYPE tbtech_http_requests_total counter"]
    with _lock:
        for (m, r, s), n in sorted(_req.items()): out.append(f'tbtech_http_requests_total{{method="{m}",route="{r}",status="{s}"}} {n}')
        out += ["# HELP tbtech_http_request_seconds request latency", "# TYPE tbtech_http_request_seconds histogram"]
        for (m, r), (b, tot, n) in sorted(_hist.items()):
            for i, ub in enumerate(BUCKETS): out.append(f'tbtech_http_request_seconds_bucket{{method="{m}",route="{r}",le="{ub}"}} {b[i]}')
            out += [f'tbtech_http_request_seconds_bucket{{method="{m}",route="{r}",le="+Inf"}} {b[-1]}', f'tbtech_http_request_seconds_sum{{method="{m}",route="{r}"}} {tot:.6f}', f'tbtech_http_request_seconds_count{{method="{m}",route="{r}"}} {n}']
        for (name, labels), n in sorted(_count.items()):
            lab = ",".join('%s="%s"' % (k, v) for k, v in labels)
            out.append("tbtech_%s_total{%s} %d" % (name, lab, n))
    out += ["# TYPE tbtech_uptime_seconds gauge", f"tbtech_uptime_seconds {time.time() - START:.0f}"]
    for k, v in (extra or {}).items(): out += [f"# TYPE tbtech_{k} gauge", f"tbtech_{k} {v}"]
    return "\n".join(out) + "\n"

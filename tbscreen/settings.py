"""Site settings kept in the same SQLite file: thresholds chosen from a local validation. Empty means 'use the model's own cut-offs'."""
import json
from . import store


def _c():
    c = store._c(); c.execute("CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT)"); return c


PUBLIC = ("clin_thr", "xray_thr")           # /api/settings returns this table to every signed-in role: only site thresholds belong in it (secrets live in internal_kv)


def get():
    with _c() as c: return {r["key"]: json.loads(r["value"]) for r in c.execute("SELECT * FROM settings") if r["key"] in PUBLIC}


def set_thresholds(clin=None, xray=None):
    """clin / xray: (low, high) probabilities or None to leave unchanged. Validates 0 < low <= high < 1."""
    with _c() as c:
        for key, v in (("clin_thr", clin), ("xray_thr", xray)):
            if v is None: continue
            lo, hi = float(v[0]), float(v[1])
            if not (0 < lo <= hi < 1): raise ValueError("thresholds must satisfy 0 < low <= high < 1")
            c.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps([round(lo, 4), round(hi, 4)])))


def reset():
    with _c() as c: c.execute("DELETE FROM settings WHERE key IN ('clin_thr','xray_thr')")


def clin_thr():
    v = get().get("clin_thr"); return tuple(v) if v else None


def xray_thr():
    v = get().get("xray_thr"); return tuple(v) if v else None

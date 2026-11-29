"""Prediction log (no names, numbers or reference codes) and the live analytics behind the Insights tab. Every number comes from real requests the server answered."""
import json, datetime as dt, os
from . import db, __version__


def log_prediction(res, latency_ms, lang="", saved=False):
    cl = res.get("clinical") or {}; xr = res.get("xray") or {}; cf = (cl.get("conformal") or {}).get("default") or {}
    with db.conn() as c:
        c.execute("INSERT INTO predictions(ts,version,mode,tier,band,overall,p,position,conformal,has_xray,saved,lang,latency_ms) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (dt.datetime.now().isoformat(timespec="seconds"), __version__, res.get("mode"), cl.get("tier"), cl.get("band"), res.get("overall"), cl.get("p"), res.get("position"), cf.get("kind"), int(bool(xr.get("band"))), int(bool(saved)), lang, round(latency_ms, 1)))


def _pct(v, q):
    if not v: return None
    v = sorted(v); i = min(len(v) - 1, int(round(q * (len(v) - 1)))); return round(v[i], 1)


def summary(days=30):
    days = max(1, min(365, int(days))); since = (dt.date.today() - dt.timedelta(days=days - 1)).isoformat(); c = db.conn()
    rows = [dict(r) for r in c.execute("SELECT ts,mode,tier,band,overall,p,conformal,has_xray,saved,latency_ms FROM predictions WHERE ts>=? ORDER BY ts", (since,))]
    by_day = {(dt.date.today() - dt.timedelta(days=i)).isoformat(): 0 for i in range(days - 1, -1, -1)}
    for r in rows: by_day[r["ts"][:10]] = by_day.get(r["ts"][:10], 0) + 1
    tally = lambda k: {str(a): sum(1 for r in rows if r[k] == a) for a in sorted({r[k] for r in rows if r[k] is not None}, key=str)}
    lat = [r["latency_ms"] for r in rows if r["latency_ms"] is not None]; ps = [r["p"] for r in rows if r["p"] is not None]
    hist = [0] * 10
    for p in ps: hist[min(9, int(p * 10))] += 1
    v = c.execute("SELECT COUNT(*), COUNT(DISTINCT ref), SUM(outcome IS NOT NULL), SUM(outcome='tb') FROM visits").fetchone()
    n = len(rows)
    return dict(days=days, version=__version__, total=n, saved=sum(r["saved"] for r in rows), with_xray=sum(r["has_xray"] for r in rows), by_day=by_day, overall=tally("overall"), modes=tally("mode"), tiers=tally("tier"),
                conformal=tally("conformal"), probability_histogram=hist, latency_ms=dict(p50=_pct(lat, .5), p95=_pct(lat, .95), max=max(lat) if lat else None),
                mean_probability=round(sum(ps) / len(ps), 4) if ps else None, uncertain_share=round(sum(1 for r in rows if r["conformal"] == "uncertain") / n, 3) if n else None,
                records=dict(visits=v[0] or 0, patients=v[1] or 0, with_outcome=v[2] or 0, tb_confirmed=v[3] or 0))


def purge(days=None):
    days = days or int(os.environ.get("TBSCREEN_PRED_DAYS", "365"))
    with db.conn() as c: return c.execute("DELETE FROM predictions WHERE ts<?", ((dt.date.today() - dt.timedelta(days=days)).isoformat(),)).rowcount

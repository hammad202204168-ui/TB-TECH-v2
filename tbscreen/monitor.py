"""Post-deployment monitor: has the mix of results drifted since the first visits? Uses only saved visits (no images, no names).
PSI (population stability index) on the 0-1 result position: below 0.10 stable, 0.10-0.25 watch, above 0.25 shift. A shift can mean a changed patient mix, a changed camera or a changed model; it does not say which."""
import numpy as np
from . import patients, store

MIN_VISITS = 60


def psi(base, recent, bins=10):
    a, b = np.asarray(base, float), np.asarray(recent, float)
    if len(a) == 0 or len(b) == 0: return None
    e = np.linspace(0, 1, bins + 1); e[-1] = 1.0000001
    pa = (np.histogram(a, e)[0] + .5) / (len(a) + .5 * bins); pb = (np.histogram(b, e)[0] + .5) / (len(b) + .5 * bins)
    return float(np.sum((pb - pa) * np.log(pb / pa)))


def noise(nb, nr, bins=5): return (bins - 1) * (1 / max(nb, 1) + 1 / max(nr, 1))


def status_from(rows):
    """rows: dicts with position (and xray_pos or None), oldest first. The index is corrected for sampling noise (about (bins-1)*(1/n1+1/n2) for two samples of the same population)."""
    n = len(rows)
    if n < MIN_VISITS: return None
    k = min(100, n // 2); base, rec = rows[:k], rows[-k:]
    raw = psi([r["position"] for r in base], [r["position"] for r in rec], 5); adj = max(0.0, raw - noise(len(base), len(rec)))
    xb, xr = [r["xray_pos"] for r in base if r["xray_pos"] is not None], [r["xray_pos"] for r in rec if r["xray_pos"] is not None]
    xadj = None
    if len(xb) >= 20 and len(xr) >= 20: xadj = max(0.0, psi(xb, xr, 5) - noise(len(xb), len(xr)))
    worst = max(x for x in (adj, xadj) if x is not None)
    return dict(status="stable" if worst < .10 else "watch" if worst < .25 else "shift", base=base, rec=rec, psi=adj, psi_raw=raw, psi_xray=xadj)


def _rate(rows): return None if not rows else round(sum(r["overall"] != "Lower" for r in rows) / len(rows), 3)


def report():
    with store._c() as c:
        patients._c()
        rows = [dict(r) for r in c.execute("SELECT age,male,overall,position,xray_pos,ts,id FROM visits WHERE position IS NOT NULL ORDER BY ts, id")]
    n = len(rows); st = status_from(rows)
    if st is None: return dict(status="insufficient", n=n, min=MIN_VISITS, subgroups={})
    base, rec, p, xp, status = st["base"], st["rec"], st["psi"], st["psi_xray"], st["status"]
    ag = lambda r: "15-34" if (r["age"] or 0) < 35 else "35-54" if r["age"] < 55 else "55+"
    sub = {"age_group": {}, "sex": {}}
    for r in rows:
        sub["age_group"].setdefault(ag(r), []).append(r); sub["sex"].setdefault("male" if r["male"] else "female", []).append(r)
    sub = {g: {lab: dict(n=len(v), flag_rate=_rate(v)) for lab, v in d.items()} for g, d in sub.items()}
    return dict(status=status, n=n, n_base=len(base), n_recent=len(rec), psi=round(p, 3), psi_raw=round(st["psi_raw"], 3), psi_xray=None if xp is None else round(xp, 3), flag_rate_base=_rate(base), flag_rate_recent=_rate(rec), subgroups=sub)

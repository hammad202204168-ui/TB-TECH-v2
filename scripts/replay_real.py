"""Replay REAL patients through the running app (HTTP, the same path a clinic uses) and compare with the labels.
These are the real TREATS rows (Zambia + South Africa), not simulated users. The final model was fitted on all of them, so this checks that the
app reproduces the trained model end to end (inputs -> tier -> probability -> band -> conformal set). Honest out-of-sample numbers are in model/real_run.json.
  python scripts/replay_real.py --url http://127.0.0.1:8000 [--limit 500]
Writes model/real_replay.json.  Nothing is saved in the app (save=false).
"""
import argparse, json, sys, concurrent.futures as cf
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np, pandas as pd, httpx
from sklearn.metrics import roc_auc_score
import train as T
AGE = {1: 20, 2: 30, 3: 40, 4: 50, 5: 60}


def payload(row, F):
    c = dict(age=AGE[int(F.age_group)], male=bool(F.male), tb_history="past" if F.prior_tb else "never", cough=bool(F.cough), cough_dur=int(F.cough_dur), fever=bool(F.fever), chestpain=bool(F.chestpain), nightsweats=bool(F.nightsweats), weightlost=bool(F.weightlost))
    if pd.notna(row.crp_value) and 0 <= row.crp_value <= 900: c["crp"] = float(row.crp_value)
    if pd.notna(row.CAD_score) and row.CAD_score >= 0: c["cad"] = float(row.CAD_score)
    return dict(clinical=c, lang="en", save=False)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--url", default="http://127.0.0.1:8000"); ap.add_argument("--limit", type=int, default=0); ap.add_argument("--workers", type=int, default=8); a = ap.parse_args()
    c = pd.read_csv(T.CSV, low_memory=False); d = c[c.Xpertculture.notna()].copy(); F = T.build(d)
    if a.limit: d = d.sample(a.limit, random_state=0); F = F.loc[d.index]
    y = d.Xpertculture.astype(int).values; items = [(payload(r, F.loc[i]), int(yy)) for (i, r), yy in zip(d.iterrows(), y)]
    cli = httpx.Client(base_url=a.url, timeout=60, limits=httpx.Limits(max_connections=a.workers))

    def one(it):
        r = cli.post("/api/screen", data={"data": json.dumps(it[0])})
        return r.status_code, (r.json() if r.status_code == 200 else r.text[:200])
    with cf.ThreadPoolExecutor(a.workers) as ex: out = list(ex.map(one, items))
    bad = [(i, o[1]) for i, o in enumerate(out) if o[0] != 200]; ok = [(o[1], items[i][1]) for i, o in enumerate(out) if o[0] == 200]
    p = np.array([j["clinical"]["p"] for j, _ in ok]); yy = np.array([l for _, l in ok]); tier = np.array([j["clinical"]["tier"] for j, _ in ok]); band = np.array([j["clinical"]["band"] for j, _ in ok])
    kind = np.array([(j["clinical"].get("conformal") or {}).get("default", {}).get("kind", "none") for j, _ in ok])
    res = dict(n_sent=len(items), n_ok=len(ok), n_failed=len(bad), first_failures=bad[:3], auc_in_sample=float(roc_auc_score(yy, p)), tiers={t: int((tier == t).sum()) for t in sorted(set(tier))},
               bands={b: dict(n=int((band == b).sum()), tb_rate=float(yy[band == b].mean()) if (band == b).any() else None) for b in ("Lower", "Intermediate", "Higher")},
               conformal_90={k: dict(n=int((kind == k).sum()), tb_rate=float(yy[kind == k].mean()) if (kind == k).any() else None) for k in sorted(set(kind))})
    tbin = np.array(["tb" in (j["clinical"].get("conformal") or {}).get("default", {}).get("labels", []) for j, _ in ok]); res["tb_kept_in_set_among_true_tb"] = float(tbin[yy == 1].mean())
    # the app's probability must equal the stored model's probability for the same inputs
    from tbscreen import engine as E
    diffs = []
    for (pl, _), (j, _) in zip([items[i] for i, o in enumerate(out) if o[0] == 200], ok):
        c0 = pl["clinical"]; x = dict(c0); x["age_group"] = E.age_to_group(c0["age"]); x["prior_tb"] = c0["tb_history"] == "past"; diffs.append(abs(E.score(x)["probability"] - j["clinical"]["p"]))
    res["max_abs_probability_difference_vs_engine"] = float(max(diffs)) if diffs else None
    (T.ROOT / "model" / "real_replay.json").write_text(json.dumps(res, indent=1)); print(json.dumps(res, indent=1))


if __name__ == "__main__": main()

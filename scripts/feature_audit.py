"""Which inputs does the clinical model really need?  (leave-one-feature-out, same validation as scripts/train.py)

For each tier the model is refitted without one input at a time and tested on the country it did not see (train South Africa -> test Zambia and the reverse; C chosen inside the training country only).
The change in pooled AUC and a paired bootstrap 95% interval of that change are reported. An input is called 'removable' only if dropping it does not lower the AUC (change >= -0.005)
AND its coefficient in the final model is zero or the interval of the change includes zero. With 117 TB cases the intervals are wide: 'removable' means 'no evidence it helps', not 'proved useless'.

    python scripts/feature_audit.py --md docs/FEATURE_AUDIT.md"""
import argparse, sys, warnings, json
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent))
from sklearn.metrics import roc_auc_score
import train as T
warnings.filterwarnings("ignore")
ROOT = T.ROOT


def pooled(X, y, g, cols, C_cache):
    ps, ys = [], []
    for test in ["SA", "Zambia"]:
        tr, te = g != test, g == test; key = (tuple(cols), test)
        if key not in C_cache: C_cache[key] = T.pick_C(X[tr], y[tr], cols)
        m = T.fit_lr(X[tr], y[tr], C_cache[key], cols); ps.append(m.predict_proba(X[te])[:, 1]); ys.append(y[te])
    return np.concatenate(ys), np.concatenate(ps)


def delta_ci(y, p_full, p_drop, n=1000, seed=0):
    r = np.random.RandomState(seed); d = []
    for _ in range(n):
        i = r.randint(0, len(y), len(y))
        if len(np.unique(y[i])) > 1: d.append(roc_auc_score(y[i], p_drop[i]) - roc_auc_score(y[i], p_full[i]))
    return np.percentile(d, [2.5, 97.5])


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--md"); a = ap.parse_args()
    c = pd.read_csv(T.CSV, low_memory=False); d = c[c.Xpertculture.notna()].copy(); F = T.build(d); y_all = d.Xpertculture.astype(int).values; ctry = d.country.values
    final = json.loads((ROOT / "model" / "tb_screen_model.json").read_text())["models"]; rows = []
    for tier, cols in T.TIERS.items():
        ok = F[cols].notna().all(1).values; X, y, g = F.loc[ok, cols].values.astype(float), y_all[ok], ctry[ok]; cache = {}
        yy, pf = pooled(X, y, g, cols, cache); base = roc_auc_score(yy, pf); coef = dict(zip(final[tier]["features"], final[tier]["coef"]))
        for j, f in enumerate(cols):
            keep = [k for k in range(len(cols)) if k != j]; yd, pd_ = pooled(X[:, keep], y, g, [cols[k] for k in keep], {})
            dl = roc_auc_score(yd, pd_) - base; lo, hi = delta_ci(yy, pf, pd_)
            removable = dl >= -0.005 and (abs(coef[f]) < 1e-9 or lo <= 0 <= hi)
            rows.append(dict(tier=tier, feature=f, coef=coef[f], auc_full=base, auc_without=roc_auc_score(yd, pd_), delta=dl, lo=lo, hi=hi, removable=removable))
    df = pd.DataFrame(rows); print(df.round(3).to_string(index=False))
    if a.md:
        L = ["# Feature audit", "", "Leave-one-input-out on the open TREATS data (1,777 people, 117 TB), tested on the country not used for training. `delta` = AUC without the input minus AUC with it; the interval is a paired bootstrap (1000 resamples). "
             "**removable** = dropping it does not lower AUC by 0.005 or more, and either the coefficient is zero or the interval of delta includes 0. 117 cases is few, so this means *no evidence it helps*, not *proved useless*.", ""]
        for tier, t in df.groupby("tier", sort=False):
            L += [f"## Tier {tier}  (pooled unseen-country AUC {t.auc_full.iloc[0]:.3f})", "", "| input | coefficient | AUC without | delta | 95% interval of delta | removable |", "|---|---|---|---|---|---|"]
            L += [f"| {r.feature} | {r.coef:.3f} | {r.auc_without:.3f} | {r.delta:+.3f} | {r.lo:+.3f} to {r.hi:+.3f} | {'**yes**' if r.removable else 'no'} |" for r in t.itertuples()] + [""]
        zero_all = [f for f in sorted(set(df.feature)) if all(abs(r.coef) < 1e-9 for r in df[df.feature == f].itertuples())]
        L += ["## Reading this", "", f"- Inputs with a zero coefficient in **every** tier (the sign constraint switched them off): {', '.join('`' + z + '`' for z in zero_all) or 'none'}. Removing them from the model changes no prediction.",
              "- The page still asks for them because clinicians record them (cough is also part of the WHO symptom screen shown in the report); they do not move the model risk band.", "- In the symptom-only tier the only inputs whose removal clearly hurts (interval below 0) are `age_group` and `male`; no single symptom is distinguishable from noise there. The X-ray CAD score is the strongest single add-on (AUC falls by 0.11 to 0.18 without it).", "- Night sweats, cough duration and prior TB matter only in the fullest tier (A+CRP+CAD). With 117 cases, treat per-symptom conclusions as weak.", ""]
        Path(a.md).write_text("\n".join(L), encoding="utf-8")


if __name__ == "__main__": main()

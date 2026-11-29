"""REAL-DATA run: conformal prediction, calibration and decision-curve analysis on the open TREATS data (Zambia + South Africa).
Nothing here is simulated. Outputs: model/tb_screen_model.json gets a `conformal` block per tier (coefficients are NOT changed),
docs/REAL_RUN.md and model/real_run.json hold the measured numbers.
  python scripts/conformal_real.py            # write everything
  python scripts/conformal_real.py --no-write # only print
"""
import json, sys, argparse
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np, pandas as pd
from sklearn.model_selection import RepeatedStratifiedKFold, train_test_split
from sklearn.metrics import roc_auc_score, brier_score_loss
from sklearn.linear_model import LogisticRegression
import train as T
from tbscreen import conformal as C
ROOT = T.ROOT


def cov_stats(p, y, cal, alpha):
    sets = [C.predict_set(float(pi), cal, alpha) for pi in p]
    k = np.array([s["kind"] for s in sets]); has_tb = np.array(["tb" in s["labels"] for s in sets]); has_nt = np.array(["not_tb" in s["labels"] for s in sets])
    return dict(coverage_tb=float(has_tb[y == 1].mean()) if (y == 1).any() else None, coverage_not_tb=float(has_nt[y == 0].mean()) if (y == 0).any() else None,
                share_uncertain=float((k == "uncertain").mean()), share_tb_not_supported=float((k == "tb_not_supported").mean()), share_tb_possible=float((k == "tb_possible").mean()), share_unusual=float((k == "unusual").mean()),
                tb_rate_when_not_supported=float(y[k == "tb_not_supported"].mean()) if (k == "tb_not_supported").any() else None, n_not_supported=int((k == "tb_not_supported").sum()))


def calib_metrics(p, y, bins=10):
    q = np.quantile(p, np.linspace(0, 1, bins + 1)); q[-1] += 1e-9; idx = np.clip(np.searchsorted(q, p, side="right") - 1, 0, bins - 1); ece = 0.0; rel = []
    for b in range(bins):
        s = idx == b
        if s.sum(): ece += s.mean() * abs(p[s].mean() - y[s].mean()); rel.append(dict(mean_pred=float(p[s].mean()), observed=float(y[s].mean()), n=int(s.sum())))
    lp = np.log(np.clip(p, 1e-6, 1 - 1e-6) / (1 - np.clip(p, 1e-6, 1 - 1e-6)))
    lr = LogisticRegression(C=1e6, max_iter=1000).fit(lp[:, None], y)
    return dict(ece=float(ece), brier=float(brier_score_loss(y, p)), slope=float(lr.coef_[0, 0]), intercept=float(lr.intercept_[0]), reliability=rel)


def decision_curve(p, y, pts=(0.05, 0.1, 0.15, 0.2, 0.3, 0.4, 0.5)):
    n, prev = len(y), y.mean(); out = []
    for t in pts:
        call = p >= t; tp, fp = (call & (y == 1)).sum(), (call & (y == 0)).sum(); w = t / (1 - t)
        out.append(dict(threshold=t, net_benefit_model=float(tp / n - fp / n * w), net_benefit_all=float(prev - (1 - prev) * w), net_benefit_none=0.0))
    return out


def oof_probs(X, y, cols, C_, reps=5, seed=3):
    oof = np.zeros(len(y)); cnt = np.zeros(len(y))
    for tr, te in RepeatedStratifiedKFold(n_splits=5, n_repeats=reps, random_state=seed).split(X, y):
        oof[te] += T.fit_lr(X[tr], y[tr], C_, cols).predict_proba(X[te])[:, 1]; cnt[te] += 1
    return oof / cnt


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--no-write", action="store_true"); ap.add_argument("--repeats", type=int, default=20); a = ap.parse_args()
    c = pd.read_csv(T.CSV, low_memory=False); d = c[c.Xpertculture.notna()].copy(); F = T.build(d); y_all = d.Xpertculture.astype(int).values; ctry = d.country.values
    M = json.load(open(ROOT / "model" / "tb_screen_model.json")); report = dict(data=dict(source="TREATS open data (LSHTM Data Compass doi:10.17037/DATA.00005150)", n_labelled=int(len(d)), n_tb=int(y_all.sum()), countries={k: int((ctry == k).sum()) for k in sorted(set(ctry))}), tiers={})
    for tier, cols in T.TIERS.items():
        ok = F[cols].notna().all(1).values; X, y, g = F.loc[ok, cols].values.astype(float), y_all[ok], ctry[ok]; m = M["models"][tier]; Cc = m["C"]
        row = dict(n=int(ok.sum()), n_tb=int(y.sum()))
        # 1) cross-fitted probabilities for the final calibration block (same recipe as train.py)
        oof = oof_probs(X, y, cols, Cc); cal_block = C.build(oof, y); cal = cal_block["cal"]
        row["oof_auc"] = float(roc_auc_score(y, oof)); row["calibration_oof"] = calib_metrics(oof, y); row["decision_curve_oof"] = decision_curve(oof, y)
        iso_p = np.array([C.calibrated(float(v), cal_block["isotonic"]) for v in oof]); row["calibration_after_isotonic_in_sample"] = calib_metrics(iso_p, y)
        # 2) honest tests of the conformal guarantee -------------------------------------------------------------------
        ex = {al: [] for al in C.ALPHAS}
        for rep in range(a.repeats):                                   # exchangeable: random 60 / 20 / 20 (train / calibrate / test) of the pooled data
            tr, rest = train_test_split(np.arange(len(y)), test_size=0.4, stratify=y, random_state=rep); ca, te = train_test_split(rest, test_size=0.5, stratify=y[rest], random_state=rep)
            mod = T.fit_lr(X[tr], y[tr], Cc, cols); pc, pt = mod.predict_proba(X[ca])[:, 1], mod.predict_proba(X[te])[:, 1]
            cl = dict(neg=sorted(pc[y[ca] == 0].tolist()), pos=sorted((1 - pc[y[ca] == 1]).tolist()))
            for al in C.ALPHAS: ex[al].append(cov_stats(pt, y[te], cl, al))
        row["exchangeable_random_split"] = {str(al): {k: float(np.nanmean([r[k] for r in v if r[k] is not None])) for k in v[0]} for al, v in ex.items()}
        xc = {}
        for test in ["SA", "Zambia"]:                                  # 3) new country: train + calibrate on the other country, test here
            trc, tec = np.where(g != test)[0], np.where(g == test)[0]
            if len(set(y[tec])) < 2 or len(set(y[trc])) < 2: continue
            a_tr, a_ca = train_test_split(trc, test_size=0.3, stratify=y[trc], random_state=0); mod = T.fit_lr(X[a_tr], y[a_tr], Cc, cols)
            pc, pt = mod.predict_proba(X[a_ca])[:, 1], mod.predict_proba(X[tec])[:, 1]; cl = dict(neg=sorted(pc[y[a_ca] == 0].tolist()), pos=sorted((1 - pc[y[a_ca] == 1]).tolist()))
            res = dict(n_test=int(len(tec)), tb_test=int(y[tec].sum()), auc=float(roc_auc_score(y[tec], pt)), mean_pred=float(pt.mean()), observed=float(y[tec].mean()), foreign_calibration={str(al): cov_stats(pt, y[tec], cl, al) for al in C.ALPHAS})
            # 4) the same country after site recalibration: 25% of the test country's own labelled rows calibrate, the rest test
            s_ca, s_te = train_test_split(tec, test_size=0.75, stratify=y[tec], random_state=0); ps_c, ps_t = mod.predict_proba(X[s_ca])[:, 1], mod.predict_proba(X[s_te])[:, 1]
            cl2 = dict(neg=sorted(ps_c[y[s_ca] == 0].tolist()), pos=sorted((1 - ps_c[y[s_ca] == 1]).tolist()))
            res["site_recalibrated"] = {str(al): cov_stats(ps_t, y[s_te], cl2, al) for al in C.ALPHAS}; res["n_site_calibration"] = int(len(s_ca)); xc[test] = res
        row["new_country"] = xc
        # 5) what the final block says for the whole labelled sample (cross-fitted, so not tuned on the same row)
        row["final_block_on_oof"] = {str(al): cov_stats(oof, y, cal, al) for al in C.ALPHAS}
        row["n_calibration"] = dict(neg=len(cal["neg"]), pos=len(cal["pos"])); report["tiers"][tier] = row
        if not a.no_write: m["conformal"] = cal_block
        e = row["exchangeable_random_split"]["0.1"]; print(f"{tier:10s} n={row['n']:5d} TB={row['n_tb']:3d} OOF AUC {row['oof_auc']:.3f} ECE {row['calibration_oof']['ece']:.3f} slope {row['calibration_oof']['slope']:.2f} | alpha .10 exchangeable: cov TB {e['coverage_tb']:.2f} nonTB {e['coverage_not_tb']:.2f} uncertain {e['share_uncertain']:.2f} not-supported {e['share_tb_not_supported']:.2f}", flush=True)
        for k, v in xc.items(): print(f"    new country {k}: AUC {v['auc']:.3f} | foreign calibration cov TB {v['foreign_calibration']['0.1']['coverage_tb']:.2f} | site recalibrated cov TB {v['site_recalibrated']['0.1']['coverage_tb']:.2f}", flush=True)
    if not a.no_write:
        M["version"] = "1.2.0"; M["conformal_note"] = "Conformal block added by scripts/conformal_real.py from out-of-fold predictions on the real TREATS rows; coefficients unchanged."
        (ROOT / "model" / "tb_screen_model.json").write_text(json.dumps(M, indent=1)); (ROOT / "model" / "real_run.json").write_text(json.dumps(report, indent=1)); print("saved")


if __name__ == "__main__": main()

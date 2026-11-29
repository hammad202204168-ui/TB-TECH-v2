"""Local validation: a clinic uploads its own patients (inputs + the later laboratory result) and gets the numbers that decide whether the tool can be trusted there:
AUC with a confidence interval, sensitivity / specificity / predictive values at each level, calibration, subgroup AUCs, and cut-offs for a chosen sensitivity.
Nothing is stored. Applying cut-offs is a separate, PIN-protected step."""
import io, math
import numpy as np
import pandas as pd
from . import engine as E

OUTCOME_COLS = ("tb", "outcome", "label", "result")
POS = {"1", "1.0", "tb", "yes", "y", "true", "positive", "pos", "tuberculosis"}
NEG = {"0", "0.0", "not_tb", "no", "n", "false", "negative", "neg", "normal"}
MAX_ROWS = 50000


def auc(y, s):
    y = np.asarray(y); s = np.asarray(s, float); n1, n0 = int(y.sum()), int((1 - y).sum())
    if n1 == 0 or n0 == 0: return None
    r = pd.Series(s).rank(method="average").to_numpy()
    return float((r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def auc_ci(y, s, reps=300, seed=0):
    y = np.asarray(y); s = np.asarray(s, float); rng = np.random.default_rng(seed); a = []
    pos, neg = np.where(y == 1)[0], np.where(y == 0)[0]
    if len(pos) < 5 or len(neg) < 5: return None
    for _ in range(reps):
        i = np.concatenate([rng.choice(pos, len(pos)), rng.choice(neg, len(neg))]); a.append(auc(y[i], s[i]))
    return [round(float(np.percentile(a, 2.5)), 3), round(float(np.percentile(a, 97.5)), 3)]


def wilson(k, n, z=1.96):
    if n == 0: return None
    p = k / n; d = 1 + z * z / n; c = p + z * z / (2 * n); h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [round((c - h) / d, 3), round((c + h) / d, 3)]


def at_cut(y, s, cut):
    """Metrics when 'flagged' means score >= cut."""
    y = np.asarray(y); f = np.asarray(s) >= cut; tp = int((f & (y == 1)).sum()); fn = int((~f & (y == 1)).sum()); fp = int((f & (y == 0)).sum()); tn = int((~f & (y == 0)).sum())
    r = lambda a, b: None if b == 0 else round(a / b, 3)
    return dict(cut=round(float(cut), 4), flagged=int(f.sum()), flagged_pct=round(100 * f.mean(), 1), sensitivity=r(tp, tp + fn), sens_ci=wilson(tp, tp + fn), specificity=r(tn, tn + fp), spec_ci=wilson(tn, tn + fp), ppv=r(tp, tp + fp), npv=r(tn, tn + fn))


def cut_for_sensitivity(y, s, target=0.90):
    """Highest cut-off that still finds at least `target` of the TB cases."""
    y = np.asarray(y); s = np.asarray(s, float); pos = np.sort(s[y == 1])
    if len(pos) == 0: return None
    k = int(math.floor((1 - target) * len(pos)))          # allow this many cases below the cut
    return float(pos[k])


def cut_for_specificity(y, s, target=0.90):
    """Lowest cut-off at which at least `target` of the people without TB stay below it."""
    y = np.asarray(y); s = np.asarray(s, float); neg = np.sort(s[y == 0])
    if len(neg) == 0: return None
    i = min(len(neg) - 1, int(math.ceil(target * len(neg))))
    return float(neg[i])


def roc_points(y, s, k=40):
    y = np.asarray(y); s = np.asarray(s, float); cuts = np.unique(np.quantile(s, np.linspace(0, 1, k)))
    out = []
    for c in cuts:
        m = at_cut(y, s, c); out.append([round(1 - (m["specificity"] or 0), 3), round(m["sensitivity"] or 0, 3)])
    return sorted(set(map(tuple, out + [(0, 0), (1, 1)])))


def calibration(y, p, bins=5):
    y = np.asarray(y); p = np.asarray(p, float); q = pd.qcut(pd.Series(p).rank(method="first"), min(bins, max(2, len(p) // 20)), labels=False)
    return [dict(n=int((q == b).sum()), predicted=round(float(p[q == b].mean()), 3), observed=round(float(y[q == b].mean()), 3)) for b in sorted(set(q))]


def _outcome(df):
    for c in OUTCOME_COLS:
        if c in df.columns:
            v = df[c].astype(str).str.strip().str.lower(); y = v.map(lambda t: 1 if t in POS else 0 if t in NEG else np.nan); return y, c
    raise ValueError("no_outcome_column")


def _sg(yy, p, flag, m):
    """AUC plus sensitivity / specificity at the Intermediate-and-above flag inside one subgroup (a single fixed threshold can behave differently by age, HIV or prior TB)."""
    f, y = flag[m], yy[m]; pos, neg = int((y == 1).sum()), int((y == 0).sum())
    return dict(n=int(m.sum()), auc=round(auc(y, p[m]), 3), sens=round(float(f[y == 1].mean()), 3) if pos else None, spec=round(float(1 - f[y == 0].mean()), 3) if neg else None)


def _tpp(y, at_low, prevalence):
    """WHO triage-test target (>= 90% sensitivity and >= 70% specificity) checked at the cut-off chosen for 90% sensitivity, and the workload that cut-off creates per 1000 people screened."""
    y = np.asarray(y)
    if not at_low or at_low["sensitivity"] is None or at_low["specificity"] is None: return None, None
    meets = at_low["sensitivity"] >= 0.9 and at_low["specificity"] >= 0.7
    tpp = dict(meets=bool(meets), target_sens=0.9, target_spec=0.7, sens=at_low["sensitivity"], spec_at_target_sens=at_low["specificity"])
    exp = prevalence * 1000; found = at_low["sensitivity"] * exp; flagged = at_low["flagged_pct"] * 10
    burden = dict(per=1000, flagged=round(flagged), tb_expected=round(exp, 1), tb_found=round(found, 1), nnt=round(flagged / found, 1) if found > 0 else None)
    if burden["nnt"] is not None and burden["nnt"] < 1: burden["nnt"] = 1.0
    return tpp, burden


def analyse(raw):
    """raw: CSV bytes. Needs a laboratory-outcome column (tb = 1/0). Clinical columns are the same as the batch template; an optional xray_prob column (0-1) is validated too."""
    if len(raw) > 8 * 1024 * 1024: raise ValueError("file_too_big")
    try: df = pd.read_csv(io.BytesIO(raw), nrows=MAX_ROWS + 1)
    except Exception: raise ValueError("not_csv")
    df.columns = [str(c).strip().lower() for c in df.columns]
    if len(df) > MAX_ROWS: raise ValueError("too_many_rows")
    y, ycol = _outcome(df); bad_y = int(y.isna().sum()); keep = ~y.isna(); df, y = df[keep].reset_index(drop=True), y[keep].astype(int).reset_index(drop=True)
    if len(df) == 0: raise ValueError("no_valid_rows")
    out = dict(n_rows=int(len(df)), n_tb=int(y.sum()), n_not=int((1 - y).sum()), outcome_column=ycol, outcome_unreadable=bad_y, warnings=[], clinical=None, xray=None)
    if out["n_tb"] < 30: out["warnings"].append("few_tb")
    if out["n_not"] < 30: out["warnings"].append("few_not")
    if out["n_rows"] < 100: out["warnings"].append("small_n")
    if out["n_rows"] and out["n_tb"] / out["n_rows"] > 0.30: out["warnings"].append("enriched")
    if "xray_prob" in df.columns:
        xp = pd.to_numeric(df["xray_prob"], errors="coerce"); ok = xp.notna() & (xp >= 0) & (xp <= 1)
        if ok.sum() >= 20 and y[ok].nunique() == 2:
            yy, ss = y[ok].to_numpy(), xp[ok].to_numpy()
            lo, hi = cut_for_sensitivity(yy, ss), cut_for_specificity(yy, ss)
            lo, hi = (lo, hi) if lo is not None and hi is not None else (None, None)
            if lo is not None and hi < lo: hi = lo
            out["xray"] = dict(n=int(ok.sum()), auc=round(auc(yy, ss), 3), auc_ci=auc_ci(yy, ss), roc=roc_points(yy, ss), at_low=at_cut(yy, ss, lo) if lo is not None else None, at_high=at_cut(yy, ss, hi) if hi is not None else None, suggested=[round(lo, 4), round(hi, 4)] if lo is not None and 0 < lo <= hi < 1 else None)
    if "age" in df.columns:
        sc = E.score_table(df.drop(columns=[c for c in ("xray_prob",) if c in df.columns]))
        ok = sc["row_status"].astype(str).str.startswith("ok") & sc["risk_percent"].notna(); out["clinical_skipped"] = int((~ok).sum())
        if ok.sum() >= 20 and y[ok].nunique() == 2:
            yy = y[ok].to_numpy(); p = (sc.loc[ok, "risk_percent"].astype(float) / 100).to_numpy(); band = sc.loc[ok, "band"].to_numpy()
            lo, hi = cut_for_sensitivity(yy, p), cut_for_specificity(yy, p)
            if lo is not None and hi is not None and hi < lo: hi = lo
            lv = {b: dict(n=int((band == b).sum()), tb=int(yy[band == b].sum()), tb_rate=None if (band == b).sum() == 0 else round(float(yy[band == b].mean()), 3)) for b in ("Lower", "Intermediate", "Higher")}
            flag = np.isin(band, ["Intermediate", "Higher"]).astype(float)
            sub = {}
            for name, col in (("sex", "male"), ("age_group", None)):
                if name == "sex" and "male" in df.columns:
                    g = df.loc[ok, "male"].astype(str).str.lower().isin(["1", "1.0", "true", "m", "male", "yes"]).to_numpy()
                    for lab, m in (("male", g), ("female", ~g)):
                        if m.sum() >= 30 and len(set(yy[m])) == 2: sub[lab] = _sg(yy, p, flag, m)
                if name == "age_group":
                    ag = pd.to_numeric(df.loc[ok, "age"], errors="coerce").to_numpy()
                    for lab, m in (("15-34", (ag >= 15) & (ag < 35)), ("35-54", (ag >= 35) & (ag < 55)), ("55+", ag >= 55)):
                        if m.sum() >= 30 and len(set(yy[m])) == 2: sub[lab] = _sg(yy, p, flag, m)
            for col, labs in (("prior_tb", ("prior TB", "no prior TB")), ("hiv", ("HIV positive", "HIV negative/unknown"))):
                if col in df.columns:
                    v = df.loc[ok, col].astype(str).str.lower().str.strip().isin(["1", "1.0", "true", "yes", "y", "past", "current", "pos", "positive"]).to_numpy()
                    for lab, m in ((labs[0], v), (labs[1], ~v)):
                        if m.sum() >= 30 and len(set(yy[m])) == 2: sub[lab] = _sg(yy, p, flag, m)
            gaps = [k for k, v in sub.items() if v.get("sens") is not None and any(w.get("sens") is not None and (abs(v["sens"] - w["sens"]) >= 0.15 or abs(v["spec"] - w["spec"]) >= 0.15) for w in sub.values())]
            if gaps: out["warnings"].append("subgroup_gap"); out["subgroup_gap"] = gaps
            out["clinical"] = dict(n=int(ok.sum()), auc=round(auc(yy, p), 3), auc_ci=auc_ci(yy, p), roc=roc_points(yy, p), levels=lv, flag_intermediate_up=at_cut(yy, flag, 1.0),
                                   flag_higher_only=at_cut(yy, (band == "Higher").astype(float), 1.0), calibration=calibration(yy, p), subgroups=sub,
                                   suggested=[round(lo, 4), round(hi, 4)] if lo is not None and 0 < lo <= hi < 1 else None, at_low=at_cut(yy, p, lo) if lo is not None else None, at_high=at_cut(yy, p, hi) if hi is not None else None)
    for k in ("clinical", "xray"):
        if out[k] and out[k].get("at_low"):
            out[k]["tpp"], out[k]["burden"] = _tpp(None, out[k]["at_low"], out["n_tb"] / out["n_rows"])
    if out["clinical"] is None and out["xray"] is None: raise ValueError("nothing_to_validate")
    return out

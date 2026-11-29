"""Conformal prediction and probability calibration for the clinical tiers. Pure Python: the calibration scores live in the model JSON.

Method: class-conditional ("Mondrian") split/cross-conformal classification. For a patient with TB probability p, the score of the label
"TB" is 1-p and of "not TB" is p. The p-value of a label is the share of calibration patients WITH THAT LABEL whose score was at least as bad.
A label stays in the prediction set when its p-value is above alpha. Guarantee (if the new patient looks like the calibration patients):
among people who truly have TB, the set contains "TB" at least 1-alpha of the time; the same for people without TB.
Sets: both labels = the model cannot separate this patient (uncertain); only TB = TB possible; only not-TB = TB not supported at this confidence; empty = unusual patient.
It is NOT a diagnosis and never says "no TB": laboratory confirmation is always needed.
"""
import bisect

ALPHAS = (0.05, 0.10, 0.20)
DEFAULT_ALPHA = 0.10


def pvalues(p, cal):
    """p: TB probability. cal: dict(neg=[sorted scores of non-TB calibration patients (= their p)], pos=[sorted scores of TB patients (= 1-p)])."""
    neg, pos = cal["neg"], cal["pos"]
    s_neg, s_pos = p, 1.0 - p                                   # candidate scores
    p_neg = (1 + len(neg) - bisect.bisect_left(neg, s_neg - 1e-12)) / (len(neg) + 1)
    p_pos = (1 + len(pos) - bisect.bisect_left(pos, s_pos - 1e-12)) / (len(pos) + 1)
    return dict(tb=p_pos, not_tb=p_neg)


def predict_set(p, cal, alpha=DEFAULT_ALPHA):
    pv = pvalues(p, cal); labels = [k for k in ("tb", "not_tb") if pv[k] > alpha]
    kind = "uncertain" if len(labels) == 2 else "tb_possible" if labels == ["tb"] else "tb_not_supported" if labels == ["not_tb"] else "unusual"
    return dict(alpha=alpha, confidence=round(1 - alpha, 3), labels=labels, kind=kind, p_tb=round(pv["tb"], 4), p_not_tb=round(pv["not_tb"], 4))


def calibrated(p, iso):
    """Isotonic recalibration of the model probability. iso: dict(x=[...], y=[...]) step function stored as breakpoints (linear in between)."""
    xs, ys = iso["x"], iso["y"]
    if p <= xs[0]: return ys[0]
    if p >= xs[-1]: return ys[-1]
    i = bisect.bisect_right(xs, p); x0, x1, y0, y1 = xs[i - 1], xs[i], ys[i - 1], ys[i]
    return y0 if x1 == x0 else y0 + (y1 - y0) * (p - x0) / (x1 - x0)


def describe(p, tier_model, alphas=ALPHAS):
    """Everything the result page needs, or None when the model has no calibration block."""
    c = tier_model.get("conformal")
    if not c: return None
    out = dict(sets=[predict_set(p, c["cal"], a) for a in alphas], default=predict_set(p, c["cal"], DEFAULT_ALPHA), n_cal=dict(neg=len(c["cal"]["neg"]), pos=len(c["cal"]["pos"])),
               method=c.get("method", ""), calibrated_probability=None)
    if c.get("isotonic"): out["calibrated_probability"] = round(calibrated(p, c["isotonic"]), 4)
    return out


def build(p, y, alpha_grid=ALPHAS):
    """Calibration block from cross-fitted (out-of-fold) probabilities p and labels y (numpy arrays)."""
    import numpy as np
    from sklearn.isotonic import IsotonicRegression
    p = np.asarray(p, float); y = np.asarray(y, int)
    neg = np.sort(np.round(p[y == 0], 5)); pos = np.sort(np.round(1 - p[y == 1], 5))
    iso = IsotonicRegression(y_min=0, y_max=1, out_of_bounds="clip").fit(p, y)
    xs = np.round(iso.X_thresholds_, 5); ys = np.round(iso.y_thresholds_, 5)
    if len(xs) > 60:                                           # keep the file small: thin the staircase, keep both ends
        k = np.unique(np.linspace(0, len(xs) - 1, 60).astype(int)); xs, ys = xs[k], ys[k]
    return dict(method="class-conditional (Mondrian) cross-conformal on out-of-fold predictions + isotonic recalibration", alphas=list(alpha_grid),
                cal=dict(neg=[float(v) for v in neg], pos=[float(v) for v in pos]), isotonic=dict(x=[float(v) for v in xs], y=[float(v) for v in ys]))

"""Chest X-ray module. Switches itself on when model/xray/xray_model.onnx and xray_config.json exist (written by scripts/train_xray.py).
Provides: probability, finding (Lower/Intermediate/Higher), position (0-1 for the gauge), occlusion map (which part of the picture drives the score) and a picture-quality check."""
import io, json, os
from pathlib import Path
import numpy as np

DIR = Path(os.environ.get("TBSCREEN_XRAY_DIR") or Path(__file__).resolve().parent.parent.parent / "model" / "xray")   # TBSCREEN_XRAY_DIR=model/xray_v2 to use another folder
_SESS = {}


def available():
    return (DIR / "xray_model.onnx").exists() and (DIR / "xray_config.json").exists()


def _cfg():
    return json.load(open(DIR / "xray_config.json"))


def check_image(image_bytes, max_mb=10):
    """Reject files that are not a usable chest X-ray picture. Raises ValueError with a short reason."""
    from PIL import Image
    if len(image_bytes) > max_mb * 1_000_000: raise ValueError(f"image larger than {max_mb} MB")
    try:
        im = Image.open(io.BytesIO(image_bytes)); im.verify()
    except Exception: raise ValueError("not a readable PNG or JPG image (DICOM must be exported to PNG/JPG first)")
    w, h = Image.open(io.BytesIO(image_bytes)).size
    if min(w, h) < 128 or max(w, h) > 12000: raise ValueError("image size looks wrong (needs at least 128 pixels on the short side)")
    return w, h


def quality(image_bytes):
    """Simple picture-quality screen. Returns dict(ok, issues) with issue keys q_small / q_dark / q_bright / q_flat."""
    from PIL import Image
    im = Image.open(io.BytesIO(image_bytes)); w, h = im.size; a = np.asarray(im.convert("L").resize((256, 256)), dtype="float32") / 255
    issues = []
    rgb = np.asarray(im.convert("RGB").resize((64, 64)), dtype="float32") / 255
    if float(np.abs(rgb[..., 0] - rgb[..., 1]).mean() + np.abs(rgb[..., 1] - rgb[..., 2]).mean()) > 0.06: issues.append("q_colour")      # a photo or screenshot, not a grey-scale radiograph
    if not 0.6 <= w / h <= 1.7: issues.append("q_aspect")
    if min(w, h) < 256: issues.append("q_small")
    if a.mean() < 0.12: issues.append("q_dark")
    if a.mean() > 0.85: issues.append("q_bright")
    if a.std() < 0.06: issues.append("q_flat")
    if _outside_reference(a): issues.append("q_ood")
    return dict(ok=not issues, issues=issues)


def picture_stats(a):
    """Four simple picture statistics (grey-scale array 0..1): mean, spread, 1st and 99th percentile of brightness."""
    return dict(mean=float(a.mean()), std=float(a.std()), p1=float(np.percentile(a, 1)), p99=float(np.percentile(a, 99)))


def _outside_reference(a):
    """Compare the picture with the range seen in the training pictures (xray_ref.json from scripts/make_xray_ref.py). Needs 2 of 4 statistics outside the 0.1-99.9 percentile range."""
    f = DIR / "xray_ref.json"
    if not f.exists(): return False
    try: ref = json.load(open(f))["range"]
    except Exception: return False
    st = picture_stats(a); return sum(not (ref[k][0] <= st[k] <= ref[k][1]) for k in st if k in ref) >= 2


def _session():
    import onnxruntime as ort
    key = str(DIR / "xray_model.onnx"); mt = (DIR / "xray_model.onnx").stat().st_mtime
    if _SESS.get("key") != (key, mt): _SESS.update(key=(key, mt), s=ort.InferenceSession(key))
    return _SESS["s"]


def _gray(image_bytes, size):
    from PIL import Image
    return np.asarray(Image.open(io.BytesIO(image_bytes)).convert("L").resize((size, size)), dtype="float32") / 255.0


def _norm(a, cfg):
    return (a - a.mean()) / (a.std() + 1e-6) if cfg.get("per_image_norm") else (a - cfg.get("mean", 0.5)) / cfg.get("std", 0.25)


def _run(norm2d, cfg):
    ch = int(cfg.get("channels", 1)); x = np.repeat(norm2d[None, None], ch, axis=1) if ch > 1 else norm2d[None, None]
    s = _session(); v = float(s.run(None, {s.get_inputs()[0].name: x.astype("float32")})[0].ravel()[-1])
    return 1 / (1 + np.exp(-v)) if cfg.get("logits", False) else v


def probability(image_bytes):
    """P(TB) from one chest X-ray picture (PNG/JPG). Raises RuntimeError when the module is not installed."""
    if not available(): raise RuntimeError("X-ray model not installed. See docs/XRAY_MODULE.md")
    cfg = _cfg(); return _run(_norm(_gray(image_bytes, int(cfg.get("size", 224))), cfg), cfg)


def conformal(prob):
    """Conformal prediction set for the X-ray probability from <model dir>/xray_conformal.json (written by scripts/evaluate_xray.py --write-conformal
    on LABELLED pictures the model never trained on). None when that file is missing."""
    f = DIR / "xray_conformal.json"
    if not f.exists(): return None
    try:
        import json
        from .. import conformal as C
        d = json.load(open(f)); cal = d["cal"]
        out = dict(sets=[C.predict_set(float(prob), cal, a) for a in C.ALPHAS], default=C.predict_set(float(prob), cal, C.DEFAULT_ALPHA), n_cal=dict(neg=len(cal["neg"]), pos=len(cal["pos"])), method=d.get("method", ""), calibrated_probability=None)
        if d.get("isotonic"): out["calibrated_probability"] = round(C.calibrated(float(prob), d["isotonic"]), 4)
        return out
    except Exception:
        return None


def _thr(thr=None):
    c = _cfg(); lo, hi = (thr if thr else (c.get("thr_low", 0.3), c.get("thr_high", 0.7))); return float(lo), float(hi)


def borderline(prob, thr=None, margin=0.05):
    """True when the probability lies within `margin` of a cut-off: a small change in the picture could flip the level."""
    lo, hi = _thr(thr); return any(abs(prob - t) <= margin for t in {lo, hi})


def finding(prob, thr=None):
    """Lower = below the 90%-sensitivity cut-off, Higher = above the 90%-specificity cut-off (both chosen on validation images). thr=(low, high) is a site override."""
    lo, hi = _thr(thr)
    return "Lower" if prob < lo else "Intermediate" if prob < hi else "Higher"


def position(prob, thr=None):
    """0..1 position for the gauge: thirds are Lower / Intermediate / Higher."""
    lo, hi = _thr(thr); hi = max(hi, lo + 1e-6)
    if prob < lo: return round(0.33 * prob / max(lo, 1e-6), 3)
    if prob < hi: return round(0.33 + 0.34 * (prob - lo) / (hi - lo), 3)
    return round(min(1.0, 0.67 + 0.33 * (prob - hi) / max(1 - hi, 1e-6)), 3)


def occlusion(image_bytes, grid=12):
    """Which part of the picture drives the score: grey out one cell at a time and see how much the score drops.
    Returns dict(prob, heat (grid x grid, 0..1), peak=(row, col)). It shows where the model looked; it is not a diagnosis of a lesion."""
    cfg = _cfg(); size = int(cfg.get("size", 224)); n = _norm(_gray(image_bytes, size), cfg); base = _run(n, cfg); fill = float(n.mean()); step = size // grid
    drop = np.zeros((grid, grid))
    for r in range(grid):
        for c in range(grid):
            m = n.copy(); m[r * step:(r + 1) * step if r < grid - 1 else size, c * step:(c + 1) * step if c < grid - 1 else size] = fill
            drop[r, c] = base - _run(m, cfg)
    pos = np.clip(drop, 0, None); heat = pos / pos.max() if pos.max() > 1e-9 else pos
    pk = np.unravel_index(int(np.argmax(pos)), pos.shape) if pos.max() > 1e-9 else None
    return dict(prob=base, heat=np.round(heat, 3).tolist(), peak=None if pk is None else (int(pk[0]), int(pk[1])), grid=grid)

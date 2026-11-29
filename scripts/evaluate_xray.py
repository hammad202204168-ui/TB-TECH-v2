"""Evaluate the installed X-ray model on a folder of labelled pictures, the way a reviewer would.
  python scripts/evaluate_xray.py --data my_test_images --out xray_eval            (model in model/xray, or set TBSCREEN_XRAY_DIR)
Folder or file names decide the label ('tuberculosis' / 'tb' = 1, 'normal' = 0). Use pictures the model NEVER saw in training, ideally from another hospital.
Writes <out>_scores.csv (usable in the app's Validation tab), <out>_report.json and <out>_report.md. It checks:
  accuracy with confidence intervals at the model's own cut-offs and at cut-offs chosen for 90% sensitivity / 90% specificity, the WHO target (90% / 70%),
  each source separately (folder name or --source-prefix), whether simple picture statistics alone predict the label (shortcut probe),
  how much the score moves when the picture is made brighter, blurrier, noisier, compressed, rotated or cropped (robustness)."""
import argparse, csv, io, json, sys, re, collections
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tbscreen.modules import xray
from tbscreen import validation as V

EXT = (".png", ".jpg", ".jpeg")


def label_of(p):
    path = "/".join(p.parts).lower()
    if "tuberculosis" in path or "/tb/" in path or "/tb_" in path or p.name.lower().startswith("tb"): return 1
    if "normal" in path: return 0
    return None


def source_of(p, root, mode):
    if mode == "prefix": return re.split(r"[_\-. ]", p.name)[0]
    for part in p.relative_to(root).parts[:-1]:           # first folder that is not just the class folder
        if part.lower() not in ("normal", "tuberculosis", "tb", "healthy"): return part
    return "all"


def stats(img_bytes):
    from PIL import Image
    a = np.asarray(Image.open(io.BytesIO(img_bytes)).convert("L").resize((128, 128)), "float32") / 255
    return [a.mean(), a.std(), np.r_[a[:6].ravel(), a[-6:].ravel(), a[:, :6].ravel(), a[:, -6:].ravel()].mean(), a[:, :64].mean() - a[:, 64:].mean(), np.percentile(a, 5), np.percentile(a, 95)]


def perturb(img_bytes, kind):
    from PIL import Image, ImageFilter, ImageEnhance
    im = Image.open(io.BytesIO(img_bytes)).convert("L")
    if kind == "brighter": im = ImageEnhance.Brightness(im).enhance(1.25)
    elif kind == "darker": im = ImageEnhance.Brightness(im).enhance(0.75)
    elif kind == "low_contrast": im = ImageEnhance.Contrast(im).enhance(0.7)
    elif kind == "high_contrast": im = ImageEnhance.Contrast(im).enhance(1.3)
    elif kind == "blur": im = im.filter(ImageFilter.GaussianBlur(2))
    elif kind == "noise":
        a = np.asarray(im, "float32"); a = np.clip(a + np.random.default_rng(0).normal(0, 8, a.shape), 0, 255); im = Image.fromarray(a.astype("uint8"))
    elif kind == "rotate_+5": im = im.rotate(5, fillcolor=int(np.asarray(im).mean()))
    elif kind == "rotate_-5": im = im.rotate(-5, fillcolor=int(np.asarray(im).mean()))
    elif kind == "crop_90":
        w, h = im.size; im = im.crop((int(w * .05), int(h * .05), int(w * .95), int(h * .95)))
    elif kind == "jpeg_30":
        b = io.BytesIO(); im.save(b, "JPEG", quality=30); return b.getvalue()
    b = io.BytesIO(); im.save(b, "PNG"); return b.getvalue()


KINDS = ["brighter", "darker", "low_contrast", "high_contrast", "blur", "noise", "rotate_+5", "rotate_-5", "crop_90", "jpeg_30"]


def probe(S, y, seed=0):
    """Cross-validated AUC of a plain logistic regression on picture statistics (brightness, contrast, border brightness, left-right difference, percentiles)."""
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import cross_val_predict, StratifiedKFold
    from sklearn.preprocessing import StandardScaler
    from sklearn.pipeline import make_pipeline
    if len(set(y)) < 2 or min(np.bincount(y)) < 10: return None
    p = cross_val_predict(make_pipeline(StandardScaler(), LogisticRegression(max_iter=500)), S, y, cv=StratifiedKFold(5, shuffle=True, random_state=seed), method="predict_proba")[:, 1]
    return round(V.auc(y, p), 3)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--data", required=True); ap.add_argument("--out", default="xray_eval"); ap.add_argument("--source-prefix", action="store_true", help="source = file name up to the first _ - . or space (default: first folder under --data)")
    ap.add_argument("--write-conformal", default="", help="write a conformal calibration file (e.g. model/xray/xray_conformal.json) from these LABELLED pictures. Use pictures the model never trained on; the same pictures must not be used to test the guarantee")
    ap.add_argument("--robust", type=int, default=60, help="pictures per class used for the robustness test (0 = skip)"); ap.add_argument("--seed", type=int, default=0); ap.add_argument("--split-csv", default="", help="xray_split.csv from train_xray.py (or --split-only); with --part it keeps only those pictures, e.g. the untouched test part of your own data"); ap.add_argument("--part", default="test", choices=["train", "validation", "test"]); ap.add_argument("--limit", type=int, default=0, help="stop after N pictures (quick trial)")
    a = ap.parse_args()
    if not xray.available(): raise SystemExit("X-ray model not found. Put xray_model.onnx and xray_config.json in model/xray (or set TBSCREEN_XRAY_DIR).")
    root = Path(a.data); rng = np.random.default_rng(a.seed); cfg = json.load(open(xray.DIR / "xray_config.json")); thr = (float(cfg.get("thr_low", .3)), float(cfg.get("thr_high", .7)))
    files = [p for p in sorted(root.rglob("*")) if p.suffix.lower() in EXT]
    if a.split_csv:
        keep = {r["file"] for r in csv.DictReader(open(a.split_csv, encoding="utf-8")) if r["part"] == a.part}; files = [p for p in files if str(p.resolve()) in keep]
        print(f"{len(files)} pictures from the '{a.part}' part (compare with the n_{a.part} in xray_report.json)")
        if a.part != "test": print("NOTE: these pictures were used for training or choosing cut-offs; the numbers will be optimistic.")
    if a.limit: files = files[: a.limit]
    rows, S, skipped = [], [], collections.Counter()
    for i, p in enumerate(files):
        lab = label_of(p)
        if lab is None: skipped["no label in path"] += 1; continue
        try:
            raw = p.read_bytes(); xray.check_image(raw); pr = xray.probability(raw); S.append(stats(raw)); rows.append(dict(file=str(p.relative_to(root)), tb=lab, xray_prob=round(pr, 5), source=source_of(p, root, "prefix" if a.source_prefix else "folder")))
        except Exception as e: skipped[str(e)[:50]] += 1
        if (i + 1) % 500 == 0: print(f"  {i + 1}/{len(files)} pictures", flush=True)
    if len(rows) < 20: raise SystemExit(f"Only {len(rows)} usable pictures ({dict(skipped)}). Check folder names contain 'tuberculosis'/'tb' and 'normal'.")
    y = np.array([r["tb"] for r in rows]); s = np.array([r["xray_prob"] for r in rows]); S = np.array(S)
    with open(a.out + "_scores.csv", "w", newline="") as f: w = csv.DictWriter(f, fieldnames=["file", "tb", "xray_prob", "source"]); w.writeheader(); w.writerows(rows)
    rep = dict(model_dir=str(xray.DIR), n=len(rows), n_tb=int(y.sum()), n_normal=int((1 - y).sum()), skipped=dict(skipped), config_thresholds=thr, warnings=[])
    if len(set(y)) < 2: raise SystemExit("Need both TB and normal pictures.")
    rep["auc"] = round(V.auc(y, s), 4); rep["auc_ci"] = V.auc_ci(y, s, 500, a.seed)
    lo90, hi90 = V.cut_for_sensitivity(y, s, .90), V.cut_for_specificity(y, s, .90)
    rep["at_config_low"] = V.at_cut(y, s, thr[0]); rep["at_config_high"] = V.at_cut(y, s, thr[1])
    rep["at_90_sensitivity"] = V.at_cut(y, s, lo90) if lo90 is not None else None; rep["at_90_specificity"] = V.at_cut(y, s, hi90) if hi90 is not None else None
    if lo90 is not None:
        m = rep["at_90_sensitivity"]; rep["who_target_met"] = bool(m["sensitivity"] >= .9 and m["specificity"] >= .7)
        sg = [min(lo90, .9999), min(max(hi90 if hi90 is not None else lo90, lo90), .9999)]; rep["suggested_thresholds"] = [round(max(sg[0], .0001), 4), round(max(sg[1], .0001), 4)]
    rep["calibration"] = V.calibration(y, s)
    sat = float(((s >= .9999) | (s <= .0001)).mean())
    if sat > .2: rep["warnings"].append(f"{round(100 * sat)}% of the scores are saturated (0 or 1). Cut-offs from such scores are unstable; check the logit scaling, or calibrate (temperature scaling) on held-out pictures.")
    if abs(thr[0] - thr[1]) < 1e-9: rep["warnings"].append("thr_low equals thr_high: the app never shows an Intermediate X-ray level. Use the suggested thresholds if you want one.")
    # per source
    src = collections.defaultdict(list)
    for i, r in enumerate(rows): src[r["source"]].append(i)
    rep["sources"] = {}
    for k, idx in src.items():
        yy, ss = y[idx], s[idx]; d = dict(n=len(idx), n_tb=int(yy.sum()), flagged_at_config_low=round(float((ss >= thr[0]).mean()), 3))
        if len(set(yy)) == 2 and min(np.bincount(yy)) >= 5: d["auc"] = round(V.auc(yy, ss), 3); m = V.at_cut(yy, ss, thr[0]); d["sensitivity"], d["specificity"] = m["sensitivity"], m["specificity"]
        rep["sources"][k] = d
    aucs = [d["auc"] for d in rep["sources"].values() if "auc" in d]
    sp = {k: d["specificity"] for k, d in rep["sources"].items() if d.get("specificity") is not None}
    if len(sp) > 1 and max(sp.values()) - min(sp.values()) > .25: rep["warnings"].append("Specificity at the model's cut-off differs by %.2f between sources (%s). Even with a good AUC in each source, one cut-off does not fit all of them: set thresholds per site or recalibrate." % (max(sp.values()) - min(sp.values()), ", ".join(f"{k} {v}" for k, v in sp.items())))
    if a.split_csv and a.part == "test" and len(rep["sources"]) < 2: rep["warnings"].append("This is the held-out test part of YOUR collection: fair for checking overfitting, but still the same hospitals. A picture set from another hospital is the real external test.")
    elif len(rep["sources"]) < 2 and not a.split_csv: rep["warnings"].append("Only one source in this folder: this is NOT an external test. Use pictures from a hospital the model never saw.")
    elif aucs and max(aucs) - min(aucs) > .05: rep["warnings"].append(f"AUC differs by {max(aucs) - min(aucs):.2f} between sources: the model may depend on the source.")
    # shortcut probe
    rep["shortcut_probe_auc"] = probe(S, y, a.seed)
    if rep["shortcut_probe_auc"] and rep["shortcut_probe_auc"] > .70: rep["warnings"].append(f"Simple picture statistics (brightness, contrast, borders) predict the label with AUC {rep['shortcut_probe_auc']}. The set itself carries a shortcut; a high model AUC here proves little.")
    for j, nm in enumerate(("mean", "std", "border_mean", "left_right_diff", "p5", "p95")):
        r_ = float(np.corrcoef(S[:, j], s)[0, 1]) if S[:, j].std() > 0 and s.std() > 0 else 0.0
        rep.setdefault("score_vs_statistic_corr", {})[nm] = round(r_, 3)
    if max(abs(v) for v in rep["score_vs_statistic_corr"].values()) > .5: rep["warnings"].append("The score is strongly correlated with a simple picture statistic (see score_vs_statistic_corr).")
    # robustness
    rep["robustness"] = {}
    if a.robust:
        pick = []
        for c in (0, 1):
            idx = np.where(y == c)[0]; pick += list(rng.choice(idx, min(a.robust, len(idx)), replace=False))
        base = {i: s[i] for i in pick}; yy = np.array([y[i] for i in pick]); b0 = np.array([base[i] for i in pick]); a0 = V.auc(yy, b0)
        for k in KINDS:
            ps = []
            for i in pick:
                raw = (root / rows[i]["file"]).read_bytes()
                try: ps.append(xray.probability(perturb(raw, k)))
                except Exception: ps.append(np.nan)
            ps = np.array(ps); ok = ~np.isnan(ps)
            if ok.sum() < 20 or len(set(yy[ok])) < 2: continue
            d = dict(auc=round(V.auc(yy[ok], ps[ok]), 3), auc_drop=round(a0 - V.auc(yy[ok], ps[ok]), 3), mean_abs_change=round(float(np.abs(ps[ok] - b0[ok]).mean()), 3), flag_change=round(float(((ps[ok] >= thr[0]) != (b0[ok] >= thr[0])).mean()), 3))
            rep["robustness"][k] = d
        bad = [k for k, d in rep["robustness"].items() if d["auc_drop"] > .03 or d["flag_change"] > .15]
        if bad: rep["warnings"].append("Sensitive to: " + ", ".join(bad) + " (AUC drop above 0.03 or more than 15% of pictures change level).")
    if a.write_conformal:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent)); from tbscreen import conformal as _C
        blk = _C.build(s, y.astype(int)); blk["source"] = f"{len(rows)} labelled pictures ({int(y.sum())} TB) scored by the installed model"; json.dump(blk, open(a.write_conformal, "w")); print("conformal calibration written to", a.write_conformal)
        rep["conformal_file"] = a.write_conformal
    json.dump(rep, open(a.out + "_report.json", "w"), indent=1, default=float)
    L = [f"# X-ray model evaluation", "", f"Model folder: `{rep['model_dir']}`. Pictures: {rep['n']} ({rep['n_tb']} TB, {rep['n_normal']} normal). Skipped: {rep['skipped'] or 'none'}.", "",
         f"**AUC {rep['auc']}** (95% CI {rep['auc_ci'][0]} to {rep['auc_ci'][1]})" if isinstance(rep["auc_ci"], (list, tuple)) else f"**AUC {rep['auc']}**", "", "| Cut-off | value | flagged % | sensitivity | specificity | PPV |", "|---|---|---|---|---|---|"]
    for nm, k in (("model low", "at_config_low"), ("model high", "at_config_high"), ("90% sensitivity", "at_90_sensitivity"), ("90% specificity", "at_90_specificity")):
        m = rep.get(k)
        if m: L.append(f"| {nm} | {m['cut']} | {m['flagged_pct']} | {m['sensitivity']} | {m['specificity']} | {m['ppv']} |")
    if "who_target_met" in rep: L += ["", f"WHO triage target (90% sensitivity with 70% specificity) at the 90%-sensitivity cut-off: **{'met' if rep['who_target_met'] else 'NOT met'}**. Suggested thresholds for the app: {rep['suggested_thresholds']}."]
    L += ["", "## Sources", "", "| Source | n | TB | AUC | sensitivity | specificity | flagged % |", "|---|---|---|---|---|---|---|"] + [f"| {k} | {d['n']} | {d['n_tb']} | {d.get('auc', '-')} | {d.get('sensitivity', '-')} | {d.get('specificity', '-')} | {round(100 * d['flagged_at_config_low'], 1)} |" for k, d in rep["sources"].items()]
    L += ["", f"Shortcut probe (statistics only) AUC: {rep['shortcut_probe_auc']}", ""]
    if rep["robustness"]: L += ["## Robustness (score after changing the picture)", "", "| Change | AUC | AUC drop | mean score change | level changed |", "|---|---|---|---|---|"] + [f"| {k} | {d['auc']} | {d['auc_drop']} | {d['mean_abs_change']} | {round(100 * d['flag_change'])}% |" for k, d in rep["robustness"].items()] + [""]
    L += ["## Warnings", ""] + ([f"- {w}" for w in rep["warnings"]] or ["None."]) + ["", "This is an evaluation of a screening aid on the pictures supplied. It is not a clinical validation."]
    open(a.out + "_report.md", "w").write("\n".join(L) + "\n"); print("\n".join(L))


if __name__ == "__main__": main()

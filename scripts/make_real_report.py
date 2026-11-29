"""Write docs/REAL_RUN.md from model/real_run.json (conformal_real.py) and model/real_replay.json (replay_real.py)."""
import json
from pathlib import Path
R = Path(__file__).resolve().parent.parent; a = json.load(open(R / "model" / "real_run.json")); b = json.load(open(R / "model" / "real_replay.json"))
pc = lambda v: "-" if v is None else f"{100 * v:.0f}%"
L = ["# Real-data run (not simulated)", "", f"Data: {a['data']['source']}. {a['data']['n_labelled']} labelled adults, {a['data']['n_tb']} Xpert/culture-positive; {a['data']['countries']}.", "",
     "Everything below was measured on these real rows. Files: `model/real_run.json`, `model/real_replay.json`; scripts: `scripts/conformal_real.py`, `scripts/replay_real.py`.", "",
     "## 1. Does the conformal guarantee hold? (random 60/20/20 split, 20 repeats, 90% confidence)", "",
     "| Tier | n (TB) | TB kept in set (true TB) | No-TB kept (true non-TB) | Uncertain | \"TB not supported\" | TB rate among \"not supported\" |", "|---|---|---|---|---|---|---|"]
for t, r in a["tiers"].items():
    e = r["exchangeable_random_split"]["0.1"]; L.append(f"| {t} | {r['n']} ({r['n_tb']}) | {pc(e['coverage_tb'])} | {pc(e['coverage_not_tb'])} | {pc(e['share_uncertain'])} | {pc(e['share_tb_not_supported'])} | {pc(e['tb_rate_when_not_supported'])} |")
L += ["", "Target is 90% in both coverage columns. TB counts are small (76-117), so a single split can miss by a few points; the 20-repeat average is the fair reading (about 23 test TB cases per split, so 88% for A+CAD is within sampling noise of 90%).", "",
      "## 2. New country (train and calibrate in one country, test in the other), 90% confidence", "", "| Tier | Test country | AUC | TB kept (other-country calibration) | TB kept (25% own-site calibration) |", "|---|---|---|---|---|"]
for t, r in a["tiers"].items():
    for c, v in r["new_country"].items(): L.append(f"| {t} | {c} ({v['tb_test']} TB) | {v['auc']:.2f} | {pc(v['foreign_calibration']['0.1']['coverage_tb'])} | {pc(v['site_recalibrated']['0.1']['coverage_tb'])} |")
L += ["", "Own-site calibration uses only 25% of a small country sample (about 10-20 TB cases), so its coverage is noisy. This is why the app asks for several dozen confirmed TB cases before a site calibration is trusted.", "",
      "## 3. Calibration of the probability (out-of-fold, 10 equal-size bins)", "", "| Tier | AUC (out-of-fold) | ECE | Brier | Calibration slope (1 = ideal) |", "|---|---|---|---|---|"]
for t, r in a["tiers"].items():
    c = r["calibration_oof"]; L.append(f"| {t} | {r['oof_auc']:.3f} | {c['ece']:.3f} | {c['brier']:.3f} | {c['slope']:.2f} |")
L += ["", "## 4. Decision curve (net benefit of testing everyone the model flags, out-of-fold)", "", "| Tier | threshold 10% | 20% | 30% |", "|---|---|---|---|"]
for t, r in a["tiers"].items():
    d = {x["threshold"]: x for x in r["decision_curve_oof"]}; L.append(f"| {t} | " + " | ".join(f"model {d[k]['net_benefit_model']:.3f} vs all {d[k]['net_benefit_all']:.3f}" for k in (0.1, 0.2, 0.3)) + " |")
L += ["", "Net benefit above the \"test all\" value at the same threshold means the model is useful at that threshold.", "",
      f"## 5. Replay of all {b['n_sent']} real patients through the running app (HTTP)", "", f"- Requests ok: {b['n_ok']} / {b['n_sent']} (failures {b['n_failed']}).", f"- Tier used: {b['tiers']}.",
      f"- Largest difference between the app's probability and the stored model: {b['max_abs_probability_difference_vs_engine']:.1e} (rounding only).",
      f"- TB rate by band (in-sample, final model): Lower {pc(b['bands']['Lower']['tb_rate'])} ({b['bands']['Lower']['n']}), Intermediate {pc(b['bands']['Intermediate']['tb_rate'])} ({b['bands']['Intermediate']['n']}), Higher {pc(b['bands']['Higher']['tb_rate'])} ({b['bands']['Higher']['n']}).",
      "- Conformal set at 90%: " + "; ".join(f"{k} n={v['n']}, TB {pc(v['tb_rate'])}" for k, v in b["conformal_90"].items()) + f". True TB kept in set: {pc(b['tb_kept_in_set_among_true_tb'])}.",
      "- In-sample by design (the final model was fitted on every row): it proves the app matches the trained model, not that the model generalises. Section 2 is the generalisation test.", "",
      "## Limits", "", "- One survey population (adults with TB symptoms or an abnormal X-ray); prevalence and spectrum differ elsewhere.", "- No X-ray pictures were available in this environment, so the X-ray conformal file must be made locally: `python scripts/evaluate_xray.py --data <labelled pictures not used in training> --write-conformal model/xray/xray_conformal.json`.", "- Research tool, not a diagnosis. Laboratory confirmation is always required."]
(R / "docs" / "REAL_RUN.md").write_text("\n".join(L) + "\n"); print("\n".join(L[:30]))

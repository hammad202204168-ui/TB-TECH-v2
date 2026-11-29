# Real-data run (not simulated)

Data: TREATS open data (LSHTM Data Compass doi:10.17037/DATA.00005150). 1777 labelled adults, 117 Xpert/culture-positive; {'SA': 455, 'Zambia': 1322}.

Everything below was measured on these real rows. Files: `model/real_run.json`, `model/real_replay.json`; scripts: `scripts/conformal_real.py`, `scripts/replay_real.py`.

## 1. Does the conformal guarantee hold? (random 60/20/20 split, 20 repeats, 90% confidence)

| Tier | n (TB) | TB kept in set (true TB) | No-TB kept (true non-TB) | Uncertain | "TB not supported" | TB rate among "not supported" |
|---|---|---|---|---|---|---|
| A | 1777 (117) | 94% | 93% | 78% | 14% | 3% |
| A+CRP | 1307 (76) | 96% | 90% | 75% | 14% | 2% |
| A+CAD | 1727 (115) | 88% | 90% | 50% | 37% | 2% |
| A+CRP+CAD | 1278 (76) | 93% | 91% | 62% | 26% | 1% |

Target is 90% in both coverage columns. TB counts are small (76-117), so a single split can miss by a few points; the 20-repeat average is the fair reading (about 23 test TB cases per split, so 88% for A+CAD is within sampling noise of 90%).

## 2. New country (train and calibrate in one country, test in the other), 90% confidence

| Tier | Test country | AUC | TB kept (other-country calibration) | TB kept (25% own-site calibration) |
|---|---|---|---|---|
| A | SA (41 TB) | 0.61 | 93% | 100% |
| A | Zambia (76 TB) | 0.62 | 100% | 84% |
| A+CRP | SA (13 TB) | 0.68 | 100% | 100% |
| A+CRP | Zambia (63 TB) | 0.68 | 100% | 100% |
| A+CAD | SA (39 TB) | 0.72 | 90% | 76% |
| A+CAD | Zambia (76 TB) | 0.82 | 93% | 86% |
| A+CRP+CAD | SA (13 TB) | 0.75 | 92% | 100% |
| A+CRP+CAD | Zambia (63 TB) | 0.79 | 100% | 83% |

Own-site calibration uses only 25% of a small country sample (about 10-20 TB cases), so its coverage is noisy. This is why the app asks for several dozen confirmed TB cases before a site calibration is trusted.

## 3. Calibration of the probability (out-of-fold, 10 equal-size bins)

| Tier | AUC (out-of-fold) | ECE | Brier | Calibration slope (1 = ideal) |
|---|---|---|---|---|
| A | 0.653 | 0.013 | 0.060 | 0.86 |
| A+CRP | 0.713 | 0.020 | 0.052 | 0.90 |
| A+CAD | 0.790 | 0.011 | 0.055 | 0.99 |
| A+CRP+CAD | 0.797 | 0.009 | 0.048 | 1.06 |

## 4. Decision curve (net benefit of testing everyone the model flags, out-of-fold)

| Tier | threshold 10% | 20% | 30% |
|---|---|---|---|
| A | model 0.006 vs all -0.038 | model -0.001 vs all -0.168 | model 0.000 vs all -0.335 |
| A+CRP | model 0.003 vs all -0.047 | model 0.005 vs all -0.177 | model 0.003 vs all -0.346 |
| A+CAD | model 0.026 vs all -0.037 | model 0.010 vs all -0.167 | model 0.005 vs all -0.333 |
| A+CRP+CAD | model 0.022 vs all -0.045 | model 0.008 vs all -0.176 | model 0.005 vs all -0.344 |

Net benefit above the "test all" value at the same threshold means the model is useful at that threshold.

## 5. Replay of all 1777 real patients through the running app (HTTP)

- Requests ok: 1777 / 1777 (failures 0).
- Tier used: {'A': 21, 'A+CAD': 449, 'A+CRP': 29, 'A+CRP+CAD': 1278}.
- Largest difference between the app's probability and the stored model: 5.0e-05 (rounding only).
- TB rate by band (in-sample, final model): Lower 1% (536), Intermediate 4% (835), Higher 20% (406).
- Conformal set at 90%: tb_not_supported n=585, TB 1%; tb_possible n=215, TB 29%; uncertain n=977, TB 5%. True TB kept in set: 95%.
- In-sample by design (the final model was fitted on every row): it proves the app matches the trained model, not that the model generalises. Section 2 is the generalisation test.

## Limits

- One survey population (adults with TB symptoms or an abnormal X-ray); prevalence and spectrum differ elsewhere.
- No X-ray pictures were available in this environment, so the X-ray conformal file must be made locally: `python scripts/evaluate_xray.py --data <labelled pictures not used in training> --write-conformal model/xray/xray_conformal.json`.
- Research tool, not a diagnosis. Laboratory confirmation is always required.

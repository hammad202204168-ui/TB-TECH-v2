# Which data trains which model

| Model | Data | How the final model is made |
|---|---|---|
| Clinical tiers (A, A+CRP, A+CAD, A+CRP+CAD) | all labelled rows from both countries | `python scripts/train.py` - the shipped coefficients are already fitted on **all** labelled rows. AUC figures in `docs/MODEL_CARD.md` come from training on one country and testing on the other, so they are honest estimates for a new place. |
| Chest X-ray (small CNN, ONNX) | your pictures (`x-ray/Normal`, `x-ray/Tuberculosis`) | The shipped file is already in `model/xray/`. `RETRAIN=1 bash run_all.sh` trains again (validated run, then `--refit-all`). |
| PROSPECT (Malawi) | not used | Cannot train or validate: no age, sex or earlier-TB columns, only 12 Xpert-positive and 16 treated, and Xpert was done only in the HIV-TB arm. Using it would add noise, not signal. |

**Important:** a model trained on every picture has no untouched test set left. Quote the AUC from step 1 (`xray_report.json`), never from the refit model. Test the final file on pictures from a hospital that was not in training before clinical use.

**Cut-offs:** the shipped config has separate cut-offs (low 0.0355, high 0.3843), so an Intermediate X-ray band exists. After any retrain run `scripts/evaluate_xray.py` on pictures from another hospital before clinical use.

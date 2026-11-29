# X-ray model card

| Item | Value |
|---|---|
| File | `model/xray/xray_model.onnx` (317 KB) with `xray_config.json` |
| Network | small convolutional network, four convolution layers, 1 grey channel, 224 x 224 input, per-image standardisation (mean 0.5, std 0.25), logit output |
| Cut-offs | low 0.0355, high 0.3843 (three bands: Lower, Intermediate, Higher; pictures within 0.05 of a cut-off are marked borderline) |
| Training report | not supplied with this model, so no AUC or sensitivity is quoted here |
| External evaluation | **not done yet** |

## How to read this honestly
- Without a training report and an evaluation on pictures from another hospital, the X-ray level is unvalidated. Public chest X-ray collections often let a model learn scanner, border or brightness cues, so internal results can look better than real use.
- The test pictures shipped with the code are synthetic, so X-ray scores in tests and screenshots have no clinical meaning.

## What to run (on the computer that has the pictures)
```bash
python scripts/make_xray_ref.py --data x-ray --out model/xray          # statistics for the "unusual picture" warning
python scripts/evaluate_xray.py --data external --out xray_eval \
    --write-conformal model/xray/xray_conformal.json
```
`external/` holds labelled pictures the model never saw, ideally from a different hospital (`Normal/` and `Tuberculosis/` folders). Open `xray_eval_report.md` for AUC, sensitivity and specificity at your cut-offs and the WHO triage target (90% sensitivity, 70% specificity).

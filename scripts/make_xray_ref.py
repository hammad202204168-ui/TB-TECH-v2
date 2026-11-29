"""Write model/xray/xray_ref.json: the range of simple picture statistics (brightness mean, spread, 1st/99th percentile) in YOUR training pictures.
The app then warns when a new picture looks different from everything the model was trained on (another scanner, a photo of a screen, a wrong crop).
No retraining needed.   python scripts/make_xray_ref.py --data x-ray --out model/xray"""
import argparse, json, random
from pathlib import Path
import numpy as np
from PIL import Image

ap = argparse.ArgumentParser(); ap.add_argument("--data", required=True); ap.add_argument("--out", default="model/xray"); ap.add_argument("--max", type=int, default=2000)
a = ap.parse_args()
files = [p for p in Path(a.data).rglob("*") if p.suffix.lower() in (".png", ".jpg", ".jpeg")]
random.seed(0); random.shuffle(files); files = files[: a.max]
if len(files) < 50: raise SystemExit(f"only {len(files)} pictures found under {a.data}; need at least 50")
S = {k: [] for k in ("mean", "std", "p1", "p99")}
for f in files:
    try: g = np.asarray(Image.open(f).convert("L").resize((256, 256)), dtype="float32") / 255
    except Exception: continue
    S["mean"].append(g.mean()); S["std"].append(g.std()); S["p1"].append(np.percentile(g, 1)); S["p99"].append(np.percentile(g, 99))
rng = {k: [float(np.percentile(v, 0.1)), float(np.percentile(v, 99.9))] for k, v in S.items()}
out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
json.dump(dict(n=len(S["mean"]), range=rng, note="percentiles 0.1 and 99.9 of the training pictures"), open(out / "xray_ref.json", "w"), indent=1)
print("wrote", out / "xray_ref.json", "from", len(S["mean"]), "pictures", rng)

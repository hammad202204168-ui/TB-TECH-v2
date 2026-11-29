"""Run the installed X-ray model over a folder of YOUR hospital's pictures and write a CSV (file, tb, xray_prob) that can be uploaded to the app's Validation tab.
Folder names decide the label: a path containing 'tuberculosis' or 'tb' = 1, 'normal' = 0.   python scripts/validate_xray.py --data my_hospital_xrays --out xray_scores.csv"""
import argparse, csv, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tbscreen.modules import xray

ap = argparse.ArgumentParser(); ap.add_argument("--data", required=True); ap.add_argument("--out", default="xray_scores.csv"); a = ap.parse_args()
if not xray.available(): raise SystemExit("X-ray model not installed in model/xray")
rows = []
for p in sorted(Path(a.data).rglob("*")):
    if p.suffix.lower() not in (".png", ".jpg", ".jpeg"): continue
    path = "/".join(p.parts).lower(); lab = 1 if ("tuberculosis" in path or "/tb/" in path or "/tb_" in path) else 0 if "normal" in path else None
    if lab is None: print("skipped (no label in path):", p); continue
    try: rows.append((p.name, lab, round(xray.probability(p.read_bytes()), 5)))
    except Exception as e: print("skipped", p, e)
with open(a.out, "w", newline="") as f: w = csv.writer(f); w.writerow(["file", "tb", "xray_prob"]); w.writerows(rows)
print("wrote", a.out, len(rows), "pictures")

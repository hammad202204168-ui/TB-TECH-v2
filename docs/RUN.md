# How to run TB TECH v2

## Windows: double-click
Install Python 3.10+, then double-click `TB-TECH.bat` (details in `docs/DEPLOYMENT.md`, section A). `launcher.py` also works on Linux and macOS: `python launcher.py`.
*Tested:* the launcher itself on Linux (start, health wait, already-running detection, clean stop). *Not tested:* the `.bat`, the PowerShell shortcut script and `build_exe.bat` on a real Windows machine. If one fails, `python launcher.py` in a terminal shows the same steps with the error.

## Everything in one command (Ubuntu / WSL)
```bash
cd TB-TECH-v2
bash run_all.sh
```
It installs everything, finds your pictures in `./x-ray` (sub-folders Normal and Tuberculosis, any capitalisation), trains the X-ray model on them if `model/xray/xray_model.onnx` is missing (validated run, then a final refit on all pictures), and starts the app on http://localhost:8000.
Options: `XRAY_DATA=/path EPOCHS=12 ARCH=resnet18 RETRAIN=1 PORT=8000 TBSCREEN_PIN=... TBSCREEN_STAFF_PIN=... PUBLIC_URL=http://your-ip:8000 bash run_all.sh`

## 1. Start the app (Windows with WSL, or Ubuntu)
```bash
cd /mnt/c/Users/PMLS/Downloads/TB-TECH-v2     # folder where you unzipped
bash setup_and_run.sh
```
Open **http://localhost:8000**. Fill the form, press **Check** - the result opens on a new page; **Back to the form** returns.

## 2. Put in your X-ray model (optional but recommended)
Copy your files to `model/xray/`:
```
model/xray/xray_model.onnx
model/xray/xray_config.json
```
(optional) `python scripts/make_xray_ref.py --data <pictures folder>` creates `xray_ref.json` (warns on unusual pictures). Restart the app.

## 3. Train on all your data (final model)
```bash
pip install torch torchvision onnx
python scripts/train_xray.py --data <folder with Normal/ and Tuberculosis/> --arch resnet18 --epochs 12 --refit-all --out model/xray
```
Read `model/xray/xray_report.json` (honest test AUC) and then check on another hospital's pictures:
```bash
python scripts/evaluate_xray.py --data <other hospital folder> --out xray_eval
```
Clinical tiers: `python scripts/train.py` (already fitted on all labelled rows).

## 3b. Conformal confidence for the X-ray (optional, needs pictures the model never saw)
```bash
python scripts/evaluate_xray.py --data <other hospital folder> --out xray_eval --write-conformal model/xray/xray_conformal.json
```
Restart the app. The result page then shows a second confidence card for the X-ray.

## 4. Settings for a real server
```bash
export PUBLIC_URL=https://your-domain      # used inside QR codes / WhatsApp links
export TBSCREEN_PIN=1234                   # protects records, settings and dashboard
export SHARE_DAYS=90                       # report link lifetime
```

## 5. Real-data check (needs the app running)
```bash
python scripts/replay_real.py --url http://127.0.0.1:8000     # all 1777 real patients through the app
python scripts/make_real_report.py                              # writes docs/REAL_RUN.md
```

## 6. Tests and load simulation
```bash
pip install -r requirements-dev.txt
python -m pytest -q                         # all tests
TBSCREEN_RATE=0 python -m uvicorn app.main:app --port 8000   # rate limit off for load tests
python scripts/simulate_users.py --url http://127.0.0.1:8000 --n 1000   # in a second terminal
```

## 7. Backend (TB TECH v2)
| What | How |
|---|---|
| Two PINs | `TBSCREEN_PIN` = admin (everything). `TBSCREEN_STAFF_PIN` = staff (screen, save, records, follow-ups, Insights). Admin only: delete patient, thresholds, revoke link, audit, System tab, backups, export, webhook, metrics |
| Health | `GET /api/health` (alive), `GET /api/ready` (database, schema, model; 503 when not ready) |
| Metrics | `GET /api/metrics` (Prometheus text, admin PIN) |
| Backups | automatic every `BACKUP_EVERY_HOURS` (24), kept `BACKUP_KEEP` (14), folder `TBSCREEN_BACKUP_DIR` (default `data/backups`); System tab or `POST /api/admin/backup` |
| Restore | stop app, copy a backup over `data/screenings.db`, delete `screenings.db-wal` and `-shm`, start app |
| Export | System tab or `GET /api/admin/export?format=csv\|ndjson\|fhir` |
| Webhook | System tab, or env `TBSCREEN_WEBHOOK_URL`; optional `TBSCREEN_WEBHOOK_SECRET` signs the body (`X-TBTech-Signature: sha256=...`). Sent for Intermediate/Higher saved visits (`TBSCREEN_WEBHOOK_ALL=1` for all), retried with back-off, no names or numbers |
| Rate limit | `TBSCREEN_RATE` requests/minute per address (default 600, 0 = off). Behind a proxy set `TBSCREEN_TRUST_PROXY=1` |
| Retried saves | send header `Idempotency-Key` (the web page does) so a retry never creates a second visit |
| Logs | JSON lines on stderr with a request id; no query strings, bodies, names or reference codes |

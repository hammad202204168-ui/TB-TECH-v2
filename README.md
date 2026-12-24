<p align="center"><img src="assets/molecunova_logo.png" width="260" alt="MolecuNova"></p>

# TB TECH v2

Clinical and chest X-ray screening for tuberculosis, with explanations and a printable report. English and Urdu.
Maintainer: Hammad Anwar, MolecuNova.

> Screening support, not a diagnosis. Only a laboratory test and a doctor can confirm or exclude TB. Results can differ between people and settings, so check the tool against your own laboratory results before relying on it.

## What it does
| You give | You get |
|---|---|
| **Clinical data** (age, sex, TB history, symptoms, optional CRP and CAD score) | a result (Lower / Indeterminate / Higher) shown on an animated dial, an impression, SHAP explanation |
| **Chest X-ray** picture (PNG/JPG) | an X-ray result, a map of where the reading looked, a picture-quality check |
| **Both** | the higher of the two levels as the overall result |

Every result comes with **suggested tests and precautions that depend on that patient's result** (level, symptoms, TB history, X-ray finding and picture quality), and a **PDF report** with the SHAP chart and the X-ray map.

## New in 8.0
**Assistant** tab (RAG over 34 open-licence TB documents, citations, Claude tool-use agent, MCP server) · accounts with roles and refresh tokens · optional Redis (cache, shared rate limit, job queue) · background jobs and worker · Prometheus + Grafana · Docker Compose, Kubernetes and CI · caramel / white / sky-blue theme · Windows double-click launcher. See [CHANGELOG](CHANGELOG.md), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md), [docs/ASSISTANT.md](docs/ASSISTANT.md).

## Run
**Windows:** double-click `TB-TECH.bat`.  **Everyone else:**
```bash
pip install -r requirements.txt
python -m uvicorn app.main:app --port 8000        # open http://localhost:8000   (or ./run.sh, or docker compose up --build)
```
Use `app.main:app` (not `app:app`). Interactive API docs: `/docs`. For a server others can reach, set `TBSCREEN_ADMIN_USER` + `TBSCREEN_ADMIN_PASSWORD` first (see docs/DEPLOYMENT.md).
Full stack: `cp .env.example .env && docker compose up --build -d`.

## Add your X-ray model (train on your own computer)
```bash
pip install torch torchvision pillow scikit-learn onnx onnxscript openpyxl
python scripts/train_xray.py --data /path/to/xray_folder --epochs 12 --out model/xray
```
Class comes from folder or file names (Tuberculosis / TB, Normal). The script tries four activation functions (ReLU, LeakyReLU, GELU, SiLU) on a residual CNN and a pretrained ResNet-18, keeps the best on a validation split, tests on held-out sources or look-alike clusters, and writes `model/xray/xray_model.onnx`, `xray_config.json` and `xray_report.json`. Restart the app: X-ray upload switches on by itself. To use another folder: `TBSCREEN_XRAY_DIR=model/xray_v2`. Read the warnings in `xray_report.json`; details in [docs/XRAY_MODULE.md](docs/XRAY_MODULE.md).

## Repository
`app/` page and entry point · `api/` endpoints · `tbscreen/` engine, advice rules, report, X-ray module · `model/` clinical model (JSON coefficients) · `scripts/` training, retraining on your own data, X-ray training, simulation · `tests/` unit, integration, API and break-it tests · `docs/` model card, break report, simulation, improvements.

## Tests
`pip install -r requirements-dev.txt && python -m pytest tests -q`

## Data and licences
See [DATA_LICENSES.md](DATA_LICENSES.md) and [docs/MODEL_CARD.md](docs/MODEL_CARD.md). Code: MIT.


## Version 3 quick start (Ubuntu / WSL)
```
bash setup_and_run.sh          # installs, starts on http://localhost:8000
bash setup_and_run.sh train    # also trains the X-ray model from ./x-ray first
```
Optional environment: `APP_NAME`, `TBSCREEN_PIN` (protects saving and the records tab), `TBSCREEN_DB`, `TBSCREEN_XRAY_DIR`, `TBSCREEN_API_KEY`.

**Limits to know.** The clinical model was fitted on 117 TB cases; the X-ray accuracy on a public mixed-source set is probably optimistic. The extra findings (HIV, Xpert, ESR ...) are fixed clinical rules, not learned from data. Report reading uses text search and OCR and can misread: always check the filled values. Test on your own hospital's data before relying on any result. Saved records contain health data: use a PIN, HTTPS and your local data-protection rules.

## New in 3.1.0
Validation tab, site thresholds, X-ray picture checks, Evidence panel, radiologist feedback, child mode and outcome dashboard. See CHANGELOG.md. Run `python scripts/make_xray_ref.py --data x-ray --out model/xray` once to enable the unusual-picture warning.

## Sharing (3.2.0)
Set `PUBLIC_URL=https://your-server` so QR codes and WhatsApp links point to your address. Report links are random tokens; anyone with the link can open that one report.

## Testing (4.0.0)
`python -m pytest -q` runs the whole suite, including a 150-user run against a real server. `python scripts/simulate_users.py --url http://127.0.0.1:8000 --n 1000` runs 1000 simulated users against a server you started (use a scratch database: `TBSCREEN_DB=/tmp/sim.db`). Environment: `PUBLIC_URL`, `SHARE_DAYS`, `TBSCREEN_PIN`.


## Run it
See [docs/RUN.md](docs/RUN.md). Which data trains which model: [docs/DATA_USAGE.md](docs/DATA_USAGE.md).

## v6 – confidence, calibration and real-data checks
- Conformal prediction sets, calibrated probability, SHAP waterfall and heat map are on every result page. See [docs/REAL_RUN.md](docs/REAL_RUN.md) for the measured coverage on real data.
- Re-run on the real data: `python scripts/conformal_real.py && python scripts/replay_real.py --url http://127.0.0.1:8000 && python scripts/make_real_report.py`
- X-ray conformal file (needs labelled pictures that were not used for training): `python scripts/evaluate_xray.py --data <folder> --write-conformal model/xray/xray_conformal.json`

## TB TECH v2 - what is new
- Live **what-if** predictor, **risk timeline**, **Insights** and **System** tabs. Real model on every request; the numbers on the Insights tab come from the server's own prediction log.
- Backend: migrations, health/ready/metrics, rate limit, idempotent saves, webhook outbox, automatic backups, CSV/NDJSON/FHIR export, admin and staff PINs. Details and settings: [docs/RUN.md](docs/RUN.md) section 7.

## Public link for other people
`SHARE=1 bash run_all.sh` prints a public https link and PINs. See `docs/PUBLIC.md` (also for a permanent server).

## Upload to GitHub
```bash
cd TB-TECH-v2
git init && git add . && git commit -m "TB TECH v2"
git branch -M main
git remote add origin https://github.com/<your-username>/TB-TECH-v2.git
git push -u origin main
```
The X-ray model (`model/xray/`, 0.3 MB) is included. Patient pictures (`x-ray/*/`) and databases are never uploaded (see `.gitignore`). Owner: Hammad Anwar, MolecuNova (MIT licence).

<p align="center"><img src="assets/tbtech.png" width="96" alt="TB TECH"></p>

# TB TECH v2

**TB screening with honest statistics.** Clinical and chest X-ray screening for tuberculosis in adults and children, a cited guidelines assistant, accounts, background jobs and a deployable stack. English and Urdu. Maintainer: Hammad Anwar, MolecuNova.

![version](https://img.shields.io/badge/version-8.2.0-C8832C) ![tests](https://img.shields.io/badge/tests-359%20passing-brightgreen) ![python](https://img.shields.io/badge/python-3.10%2B-blue) ![cite](https://img.shields.io/badge/cite-CITATION.cff-38A6E0) ![license](https://img.shields.io/badge/license-MIT-F6C44F) ![api](https://img.shields.io/badge/API-FastAPI%20%2B%20Uvicorn-38A6E0)

![Home](docs/screenshots/01_home.png)

> Screening support, not a diagnosis. Only a laboratory test (Xpert or culture) and a doctor can confirm or exclude TB. Research software: real patient use needs your own validation and ethics approval.

## What is complete, and what needs your machine

| Capability | Status |
|---|---|
| Clinical model (4 tiers: symptoms, + CRP, + X-ray CAD score, + both), conformal certainty, calibrated probability, SHAP explanation, what-if predictor | ✅ done and tested |
| Chest X-ray module (small CNN, quality check, heat map) | ✅ done and tested (needs the bundled model files) |
| **Assistant**: hybrid retrieval over 163 open-licence documents (5,408 passages) with citations; Claude tool-use agent; MCP server | ✅ done and tested; answer-bearing passage in the top 5 for 87% of 46 + 83-87% of 30 unseen TB questions ([CITATION_EVAL](docs/CITATION_EVAL.md)); out-of-scope gate refuses 45 of 55 unseen off-topic questions, keeps 24 of 25 in-scope ([SCOPE_EVAL](docs/SCOPE_EVAL.md)) |
| Accounts (JWT, roles, refresh rotation), rate limits, Redis cache and queue, background worker | ✅ done and tested with a real Redis |
| Docker image, Compose stack (nginx, replicas, Redis, Qdrant, Prometheus, Grafana) | ✅ image built and run; Compose file validated |
| Kubernetes manifests, GitHub Actions workflow | 🟡 schema-validated, not run on a real cluster / on GitHub yet |
| Live Claude answers | 🟡 code tested against a stand-in client; needs `ANTHROPIC_API_KEY` to try |
| Windows double-click launcher (`TB-TECH.bat`) | 🟡 launcher logic tested on Linux; the `.bat` / shortcut scripts not run on Windows |
| LoRA fine-tune of a small open model on the citation format | 🔵 dataset builder tested; trainer needs a GPU and was not run. Claude itself cannot be fine-tuned |

Details: [docs/MODEL_CARD.md](docs/MODEL_CARD.md), [docs/FEATURE_AUDIT.md](docs/FEATURE_AUDIT.md), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Why

- Only **117 TB cases** in the open training data (1,777 people): simple, inspectable, sign-constrained models beat anything fancier when tested on an unseen country.
- Symptom-only screening transfers poorly (AUC 0.61 on an unseen country); adding an X-ray CAD score and CRP lifts it to 0.78. The app shows this instead of hiding it.
- Only age, sex and the X-ray CAD score clearly matter in the audit; single symptoms are not distinguishable from noise at this sample size.

## Features

| | |
|---|---|
| 🩺 **Clinical screening** | Lower / Intermediate / Higher result with reasons, suggested tests and precautions that depend on the result |
| 🫁 **Chest X-ray** | CNN reading with a quality check and a map of where it looked |
| 🎚️ **Certainty** | Conformal prediction at 95 / 90 / 80 %, calibrated probability, SHAP waterfall |
| 💬 **Assistant** | Ask about guidelines; every answer shows its sources and licence; phone numbers, e-mails and CNICs are stripped first (names are not detected) |
| 🔐 **Accounts** | admin / staff / viewer, lock-out, refresh-token reuse detection |
| ⚡ **Jobs** | Bulk CSV screening and knowledge-base sync through a Redis queue |
| 📈 **Monitoring** | Prometheus metrics, Grafana dashboard, alerts |
| 🧩 **MCP server** | `search_guidelines`, `screen_patient`, `model_facts` for Claude Desktop |
| 🌍 **English and Urdu** | Right-to-left layout, printable report |

| Screening | Result | Assistant | Validation |
|---|---|---|---|
| ![](docs/screenshots/02_screen_form.png) | ![](docs/screenshots/03_result.png) | ![](docs/screenshots/04_assistant.png) | ![](docs/screenshots/05_validation.png) |

| Dark | Mobile |
|---|---|
| ![](docs/screenshots/06_dark.png) | <img src="docs/screenshots/07_mobile.png" width="260"> |

## What is new in 8.0
**Assistant** tab (RAG over 163 open-licence TB documents, citations, Claude tool-use agent, MCP server) · accounts with roles and refresh tokens · optional Redis (cache, shared rate limit, job queue) · background jobs and worker · Prometheus + Grafana · Docker Compose, Kubernetes and CI · caramel / white / sky-blue theme · Windows double-click launcher. See [CHANGELOG](CHANGELOG.md), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md), [docs/ASSISTANT.md](docs/ASSISTANT.md).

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

## Reproduce the assistant's scope results
Anyone who downloads the project gets the same numbers: the gate is keyword statistics over the shipped 163 documents, so it does not depend on your machine, your embedder or an API key.

```bash
pip install -r requirements-dev.txt
python scripts/eval_scope.py          # prints the table in docs/SCOPE_EVAL.md
python -m pytest tests/test_scope_regression.py   # fails if the published numbers get worse (also runs in CI)
python scripts/eval_rag.py            # retrieval quality (hit@5), needs the embedding model for the full result
```

## Cite
See [`CITATION.cff`](CITATION.cff) (Anwar, 2026). Please also cite the training dataset, the TREATS CRP screening data (doi:10.17037/DATA.00005150).

## Licence
MIT. Data remain under their original licences (see [DATA_LICENSES.md](DATA_LICENSES.md)).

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

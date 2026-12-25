# Changelog

## 8.2.0 - a bigger knowledge base and a citation test
- **Knowledge base 34 -> 163 open-licence documents (5,408 passages)** from Europe PMC (plain CC BY) and CDC; `scripts/discover_knowledge.py` finds them by topic, `scripts/fetch_knowledge.py` downloads and licence-checks them.
- `scripts/eval_citations.py`, `knowledge/eval_tb_unseen.jsonl`: unseen TB questions scored on whether an answer-bearing passage is cited. 54% -> 87% (set A), 83% on held-out set B. `docs/CITATION_EVAL.md` lists the limits (not 100%).
- Scope gate: passage-level coverage test, hyphenated words split ('post-TB'), more topic words (Mantoux, DOT, IGRA). Out-of-scope refusal on unseen test3 stays 45/55; in-scope kept 24/25.

## 8.1.1 - the assistant admits what it does not know
- **Scope gate** in front of the knowledge base (`KnowledgeBase.support`, `knowledge/topic_terms.txt`): off-topic questions get no passages and `in_scope: false` instead of "the nearest TB paragraph". English and Urdu topic words; refuses price/salary/university/app-style intents even with TB words. Unseen test: 45 of 55 out-of-scope questions refused (100 % of unrelated and other-medicine questions, 60 % of TB-flavoured ones), 25 of 25 in-scope kept. Before: 0 % refused. See `docs/SCOPE_EVAL.md`.
- `scripts/eval_scope.py` and `knowledge/eval_oos.jsonl` (about 250 questions, dev/unseen split).
- No-API-key answers now say the passages "may not answer it, so check the source".

## 8.1.0 - gold edition
- **Palette:** bright caramel brown, gold, black, white and sky blue replace the violet/pink/orange look (`effector.css`, last block). Black text on gold buttons and the active tab, black-to-caramel-to-gold hero, new app icon and `theme-color`. Risk colours (green / amber / red) and the mascot's per-level colours keep their meaning.
- **More motion (`alive.js`, `alive.css`):** the lungs mascot is rigged on every screen (breathing lobes with GSAP, floating, lub-dub heartbeat, random blinking, pupils that follow the pointer, sparkles twinkling with anime.js, squish on click); facts ticker; floating crosses; cursor glow; magnetic buttons; tilting stat cards; headings that draw their underline on scroll; staggered entrance of cards when a tab or the result page opens; ripple and spring on checkboxes; button shine. Everything is skipped under `prefers-reduced-motion`.

## 8.0.0 - platform release
- **Assistant (new tab).** Retrieval-augmented answers about TB from 34 open-licence documents (971 passages), with a source and licence under every answer. Claude (tool-use agent: `search_guidelines`, `screen_patient`, `model_facts`) when `ANTHROPIC_API_KEY` is set; quotes from the sources when it is not. Phone numbers, e-mail addresses, CNIC numbers and links are removed before anything leaves the server (names are not detected: the page warns not to type them). Retrieval: BM25 + bge-small embeddings, fused with RRF, in Qdrant (embedded, or a server via `QDRANT_URL`). Measured on 30 questions: hybrid hit@5 = 1.00, MRR 0.94 (`docs/RAG_EVAL.md`).
- **MCP server** (`python -m tbscreen.mcp_server`, stdio or `--http`) exposing the same three tools and the source documents, for Claude Desktop and other MCP clients.
- **Accounts.** Username + password (scrypt), JWT access tokens (15 min) with rotating refresh tokens and reuse detection, roles admin / staff / viewer, lock-out after 5 failures. The old PINs still work.
- **Redis** (optional, `REDIS_URL`): shared cache, token-bucket rate limit (Lua, atomic), job queue with retry, back-off, dead-letter and a reaper. Without Redis everything falls back to per-process memory and the SQLite job table.
- **Background jobs:** bulk screening of a CSV, knowledge-base sync and document upload; run by the API process or a separate `python -m tbscreen.worker`.
- **Monitoring:** Prometheus alerts, a Grafana dashboard, `redis_up`, knowledge-base and queue gauges.
- **Deployment:** Dockerfile fixed (OCR tools, non-root, health check, bundled embedding model), full `docker-compose.yml` (nginx load balancer, API replicas, worker, Redis, Qdrant, Prometheus, Grafana), Kubernetes manifests (HPA, PDB, network policy, ingress), CI that runs the tests with a real Redis, lints, validates manifests, builds and pushes the image.
- **EffectorLens look (`effector.css`, `effector.js`):** violet > pink > orange gradients, drifting blobs, floating glass navigation that holds the tabs, animated gradient hero with floating bacilli and a heartbeat line, glass stat cards with gradient numbers, hero only on the first screen. New violet icon. Screenshots in `docs/screenshots/`. The caramel layer below is kept as the base it builds on.
- **Theme and design (base layer):** caramel brown, white and sky blue (`theme.css`); a hairline design layer (`design.css`): 1px borders with a lit top edge, cursor-spotlight cards, dotted-grid header, gradient headline, pill tab control, stat strip (real numbers from the model card), dark mode. Risk colours keep their meaning.
- **Motion (`motion.js`, libraries bundled in `app/static/vendor/`):** Lenis smooth scroll, GSAP opening timeline and scroll reveals, Motion springs (tab pill, buttons), anime.js (self-drawing ECG line, count-up), AutoAnimate (chat, records, pills). All off under reduced-motion; content is never left hidden if a library fails.
- **Windows:** `TB-TECH.bat` + `Create-Desktop-Shortcut.ps1` + `assets/tbtech.ico`: double-click, the app starts and opens in the browser. (Written for Windows; see `docs/RUN.md` for what was and was not tested.)
- **Found and fixed while testing (never released):** the signing key was first stored in the `settings` table, which `GET /api/settings` returns to every signed-in user. It now lives in `internal_kv` (migration 5, which also moves any such row), `settings.get()` returns only the two threshold keys, and a regression test covers it.
- **Fix:** `tbscreen/obs.py` used a Python 3.12-only f-string and failed to import on 3.10 / 3.11.
- **Removed:** the unused `.streamlit/` folder; `scipy`, `requests`, `pypdf`, `openpyxl`, `pytest`, `httpx` moved out of the runtime requirements.
- **Feature audit** (`docs/FEATURE_AUDIT.md`): leave-one-input-out on unseen-country data. The model itself is unchanged.
- `scripts/build_sft_data.py` and `scripts/finetune_lora.py`: optional LoRA fine-tune of a small open model on the citation format (trainer not run here; Claude itself is not fine-tuned).

## 7.0.0 - TB TECH v2
- **Public link:** `SHARE=1 bash run_all.sh` (Cloudflare quick tunnel, PINs required) and `docs/PUBLIC.md`.
- **Brighter palette** for every section.
- **Aesthetic theme.** Each section has its own colour that glides as you move (`aesthetic.css/js`), light and dark themes, sliding tab indicator, scroll progress bar, back-to-top, card reveal, button ripple, hero parallax, keys 1-6 switch sections.
- **Project report (PDF)** in `docs/` and served at `/static/TB-TECH-v2-Report.pdf`.
- **Fix:** the Sex selector was broken by a CSS class clash with the Insights bar (`.seg` vs `.stk`).
- **New name: TB TECH v2.**
- Ships with the trained X-ray model in `model/xray/` (small 4-layer CNN, 224 px, 1 channel, cut-offs 0.035 / 0.384) and runs a start-up self-check on it.
- `bash run_all.sh`: one command that installs, trains the X-ray model on `./x-ray` when no model exists, and starts the app.
- **What-if predictor** on the result page: change an answer or add CRP / CAD and the real model recalculates live (`POST /api/whatif`, nothing saved). **Risk timeline** across a patient's visits.
- **Insights tab** (live analytics from the prediction log) and **System tab** (status, backups, export, webhook, jobs).
- **Backend platform:** versioned all-or-nothing migrations, pooled WAL connections, JSON logs with request ids, `/api/health` `/api/ready` `/api/metrics`, rate limiting, idempotent saves, durable job queue with webhook outbox (signed, retried), automatic verified backups, CSV / NDJSON / FHIR export, admin and staff roles, gzip and cache headers.
- UI: toasts, skeleton loaders, animated charts, page swap animation, server pulse; charts stay left-to-right in Urdu.

## 6.0.0
- **Conformal prediction** on every clinical result: at 95 / 90 / 80% confidence the page shows which answers the model can still support ("TB possible", "No TB possible"), flags patients the model cannot separate (uncertain) and patients unlike the reference data (unusual). Class-conditional (Mondrian) cross-conformal, calibration scores stored in the model file, no ML library needed at run time. It never says "no TB".
- **Calibrated probability** (isotonic) next to the score: "about X in 100 people with this score had TB in the reference data".
- **SHAP waterfall**: average person -> this person, one step per answer, in the Why-this-result card (exact linear SHAP, other answers grouped).
- **Better X-ray heat map**: 12x12 occlusion grid, smooth colour map, strength slider and a hold-to-see-original button. X-ray conformal sets appear when `model/xray/xray_conformal.json` exists (made by `evaluate_xray.py --write-conformal` from labelled pictures the model never trained on).
- **Real-data run, not simulated**: `scripts/conformal_real.py` (coverage on random splits, on a new country and after own-site calibration, calibration metrics, decision curve) and `scripts/replay_real.py` (all 1777 real TREATS patients through the running app). Results in `docs/REAL_RUN.md`.
- Fixed: `segno` (QR codes) was missing from `requirements.txt`, so a fresh install failed at start-up.

## 5.0.0
- **Result opens on its own page.** After "Check" the answer opens as a separate screen (own address `#result`, browser Back returns to the form, Print and New patient buttons on top). Smooth page transition, scanning loading screen while the model works.
- New publication-style look: indigo / cyan palette, aurora hero, accent rules on headings, animated score ring that fills to the result, staggered card entrance, view transitions. All motion is switched off for people who ask for reduced motion.
- `train_xray.py --refit-all`: after the normal validated run, trains the chosen design again on ALL pictures and exports that final model (cut-offs stay those found on validation pictures).
- `docs/DATA_USAGE.md` says exactly which data trains which model and why PROSPECT cannot be used. `docs/RUN.md` is the run guide.

## 4.1.1
- `train_xray.py --split-only` rebuilds the train / validation / test split of a model you already trained and writes `xray_split.csv`; `evaluate_xray.py --split-csv ... --part test` then evaluates only the untouched test pictures (no need to upload the model or pictures anywhere).

## 4.1.0
- Fixed: an X-ray picture flagged as colour, odd shape or unusual could crash the result page (missing text for three picture-quality notes). Found by testing with a real ONNX model in place; test added for every quality key in both languages.
- New `scripts/evaluate_xray.py`: external evaluation of an installed model (per-source accuracy, WHO target, shortcut probe, robustness to brightness / contrast / blur / noise / JPEG / rotation / crop, suggested thresholds, saturation warning) and a CSV for the Validation tab.
- X-ray path now tested end to end with a small stand-in ONNX model (`tests/xray_fixture.py`): upload, heat map, quality checks, site thresholds, borderline, cautions, PDF, scripts. 250+ tests.
- 1000-user simulation re-run with the X-ray path active: 0 failures.
- `docs/XRAY_MODEL_CARD.md` from your own training report, with the points to check before relying on it.

## 4.0.0
- WHO-style next-step pathway on every result (four-symptom screen, CRP, X-ray, laboratory test); laboratory confirmation is never marked done.
- Risk-group chips and X-ray cautions (age 65+, earlier TB, HIV); new evidence entries (WHO target not met in a meta-analysis, software updates, household contacts, undernutrition).
- Validation: WHO triage target check (90% sensitivity / 70% specificity) and referral burden per 1000 screened.
- Drift monitor with noise-corrected change index and subgroup flag rates; audit log for threshold changes and revoked links.
- Follow-up due list with overdue days and a calendar (.ics) file.
- Report links expire (SHARE_DAYS, default 90) and can be turned off; SMS link next to WhatsApp; PDF is built after the answer is sent.
- Symptom-only tier: chest pain without any of the four WHO symptoms is capped at Intermediate (found by the simulation).
- More motion: scroll reveal, button ripple, mascot tilt, step-by-step path animation, chip pop-in, status light.
- Tests: 250 automated tests including a 150-user server run; `scripts/simulate_users.py` runs 1000 users (docs/SIMULATION_1000.md).

## 3.2.0
- QR code on every saved report (and on the PDF) that opens a public page showing only the report number, date and result level; the full PDF (English and Urdu) is kept for that link.
- Optional WhatsApp number with a consent tick: stored in its own table, kept out of CSV export, deleted with the record; the app builds the WhatsApp message with the report number and link.
- New navy/teal interface, ECG header trace, lens ring, scan-line QR card; offline app shell that never caches patient data.
- Validation: warning for enriched samples; subgroup sensitivity/specificity by sex, age, HIV and prior TB with a gap warning.
- docs/LITERATURE_GAPS.md.

## 3.1.0
- Validation tab: upload a CSV with a laboratory outcome column (tb = 1/0, optional xray_prob) and see AUC with confidence interval, sensitivity/specificity with Wilson intervals, calibration, subgroups and suggested local cut-offs. Nothing is stored.
- Site thresholds: apply the suggested cut-offs for this site (PIN needed if set); results are marked as using site thresholds; reset any time.
- X-ray picture checks: out-of-distribution warning against `xray_ref.json` (made once with `scripts/make_xray_ref.py`), colour and odd-shape checks, borderline flag; `scripts/validate_xray.py` for a folder of labelled images.
- WHO-based extras: CRP above 5 mg/L in a person with HIV is treated as a supporting finding; an Evidence panel lists short paraphrased WHO / review statements with source links.
- Radiologist feedback (agree / disagree) on the heat map, stored without the image.
- Child mode (under 15): rule-based symptom and contact screen with a bilingual PDF; no model, no X-ray.
- Outcome dashboard: visits, tested, confirmed, flagged-sensitivity (with a verification-bias note).

## 3.0.0
- New name: TBTech Lens (set another with the APP_NAME environment variable).
- Every saved visit gets a report number (TBL-year-id-check letter) printed on the PDF; typing it in Records, or uploading the PDF again, finds the saved record.
- Patient records: visits saved under a reference code (age, sex, symptoms, results; never names, phone or ID numbers, never the X-ray picture); trend against the last visit (improving / similar / worsening score), follow-up date, laboratory outcome entry, delete and CSV export, optional PIN (TBSCREEN_PIN).
- Baby-lungs mascot that changes with the result, in the page and in the PDF; brighter theme, animated header and result motion.
- PDF report in English, Urdu or both; cause and spread of TB, patient-specific points, SHAP chart in plain language, trend chart, follow-up.
- Upload a lab or clinic report (PDF, photo, text): values are read, filled into the form and shown with the line they came from; nothing is stored.
- More inputs as transparent rules (not model-trained): extra symptoms, HIV, diabetes, contact, smoking, BMI, ESR, WBC, Hb, Xpert, smear, culture, IGRA, skin test. They can raise the level, never lower it.
- Clinical model retrained with sign constraints (symptoms, CRP, CAD cannot lower risk).
## 1.0.0
- Four model tiers (symptoms; +CRP; +CAD; +CRP+CAD), exact linear SHAP explanations, FastAPI backend, SQLite log, local validation, English/Urdu Streamlit app, X-ray module slot, `add_tier.py` retraining.
- Break-it test round (see docs/BREAK_REPORT.md): strict yes/no parsing, input clipping, CAD-scale warning, model-file validation, API field/size limits, CSV formula neutralisation, age in years for batch files.

## 1.1.0
- New web page (brown/gold theme, animated 3D result dial, English/Urdu) with three modes: clinical, chest X-ray, both.
- Result-specific impression, suggested tests and precautions; PDF report with SHAP chart, X-ray map and advice.
- X-ray module: occlusion map, picture-quality check, gauge position. `train_xray.py`: activation sweep, ResNet-18, held-out sources/clusters.
- Symptom-free people with only demographics are reported as Lower (no symptom, nothing to screen on).
- Neutral wording: no country or training-data statements on screen. Streamlit UI retired.

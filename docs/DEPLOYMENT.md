# Deployment

## A. One computer (Windows, double-click)
1. Install Python 3.10+ from python.org (tick *Add python.exe to PATH*).
2. Unzip the project. Double-click **TB-TECH.bat**. First start installs the packages (a few minutes, internet needed), then the browser opens at `http://127.0.0.1:8000`.
3. Optional: right-click `Create-Desktop-Shortcut.ps1` > *Run with PowerShell* for a Desktop icon with the TB TECH logo.
Close the black window to stop. Data is kept in `data/`.

## B. Docker Compose (one server)
```bash
cp .env.example .env        # set the passwords and secrets
docker compose up --build -d
# app http://localhost   Grafana http://localhost:3000   Prometheus http://localhost:9090
docker compose up -d --scale api=4
```
Put TLS in front (Caddy, or nginx with certbot) before exposing it. Set `PUBLIC_URL`.

## C. Kubernetes
```bash
kubectl apply -f deploy/k8s/namespace.yaml
kubectl -n tbtech create secret generic tbtech-secrets --from-literal=TBSCREEN_ADMIN_USER=admin ...   # see deploy/k8s/secret.example.yaml
kubectl apply -k deploy/k8s
```
Edit the host in `ingress.yaml` and `PUBLIC_URL` in `configmap.yaml`. The data volume must be **ReadWriteMany** for more than one API replica (see `docs/ARCHITECTURE.md`).
The GitHub workflow builds the image to `ghcr.io/<owner>/<repo>` and, if the repository secret `KUBE_CONFIG` exists, rolls it out.

## D. Render / Railway (simplest public link)
Docker deploy from the repo, one instance, a persistent disk at `/srv/data`, env vars `TBSCREEN_ADMIN_USER`, `TBSCREEN_ADMIN_PASSWORD`, `TBSCREEN_JWT_SECRET`, `PUBLIC_URL`, `TBSCREEN_TRUST_PROXY=1`, optional `ANTHROPIC_API_KEY`.

## Environment variables
| Variable | Meaning |
|---|---|
| `TBSCREEN_ADMIN_USER` / `TBSCREEN_ADMIN_PASSWORD` | Creates the first admin at start-up if there are no users. **Set these on any server that is reachable by others**: with no PIN and no user the app is open and the first visitor could create the admin. |
| `TBSCREEN_JWT_SECRET` | Token signing key. If unset, a random one is stored in the database (fine for one node; set it explicitly for several). |
| `TBSCREEN_PIN`, `TBSCREEN_STAFF_PIN` | Old shared PINs (admin / staff). |
| `REDIS_URL` | Shared cache, rate limit and queue. |
| `QDRANT_URL` | Vector database server. Empty = embedded, single process. |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` | Turns on written answers from Claude. Without it the assistant shows source quotes. |
| `TBSCREEN_WORKER=external` | API pods do not run jobs; run `python -m tbscreen.worker` instead. |
| `TBSCREEN_METRICS_TOKEN` | Bearer token for Prometheus. |
| `TBSCREEN_AI_PATIENT_TOOLS=0` | Stops the assistant from calling the patient screening tool. |
| `TBSCREEN_TRUST_PROXY=1` | Use the last `X-Forwarded-For` entry as the client address (only behind a proxy you control). |

## Privacy
Use clinic reference codes only: no names, no phone numbers. With an API key set, assistant questions go to Anthropic after phone numbers, e-mail, CNIC numbers and links are removed (names are not detected); leave the key unset to keep everything on your server. This is research software: clinical use needs your own validation and ethics approval.

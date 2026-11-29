# Public link (so other people can use the app)

## Quick link from your own computer (free, no account)
```bash
SHARE=1 bash run_all.sh
```
The script downloads `cloudflared` once, opens a Cloudflare quick tunnel and prints a link like `https://something.trycloudflare.com`, plus an **Admin PIN** and a **Staff PIN** (made for you, or set `TBSCREEN_PIN` and `TBSCREEN_STAFF_PIN` first). Send the link and the Staff PIN to your colleagues.

- The link works only while your computer is on and the window stays open. It changes every time you start.
- All patient records are saved on your computer (`data/screenings.db`), not in the cloud.
- A public link is never started without PINs.

## Permanent link (a server that stays on)
The folder has a `Dockerfile`, so any container host works (Render, Railway, Fly.io, a VPS):
1. Push the folder to GitHub, create a web service from the repository (Docker).
2. Set these environment variables: `TBSCREEN_PIN`, `TBSCREEN_STAFF_PIN`, `PUBLIC_URL` (the https address you are given), `TBSCREEN_TRUST_PROXY=1`.
3. Attach a persistent disk and point `TBSCREEN_DB` at it (for example `/srv/data/screenings.db`), otherwise records disappear when the service restarts.

## Before real patients use it
- Get permission to store patient data and follow your hospital's rules. Use https only (both options above are https).
- Use strong PINs and change them if shared widely. Backups run automatically; copy them off the server.
- The tool is screening support, not a diagnosis.

#!/usr/bin/env bash
# ONE COMMAND for everything on Ubuntu / WSL:   bash run_all.sh
#   1. installs the system tools and Python packages (first run only)
#   2. finds your X-ray pictures (folder ./x-ray or XRAY_DATA=/path) with a Normal and a TB sub-folder (any capitalisation)
#   3. trains the X-ray model if model/xray/xray_model.onnx does not exist yet (validated run, then refit on ALL pictures), builds xray_ref.json
#   4. starts TB TECH v2 on http://localhost:8000
# Options (environment variables, all optional):
#   SHARE=1 bash run_all.sh   -> public https link for other people (PINs are created for you)
#   XRAY_DATA=/path/to/pictures   EPOCHS=12   ARCH=resnet18   RETRAIN=1 (train again even if a model exists)
#   PORT=8000   TBSCREEN_PIN=...  TBSCREEN_STAFF_PIN=...  PUBLIC_URL=http://your-ip:8000   TBSCREEN_RATE=600
#   NO_START=1 (stop after training)   SKIP_INSTALL=1 (packages already installed)   PY=/path/to/python
set -e
cd "$(dirname "$0")"
PORT="${PORT:-8000}"; EPOCHS="${EPOCHS:-12}"; ARCH="${ARCH:-resnet18}"

if [ -z "$SKIP_INSTALL" ]; then
  if sudo -n true 2>/dev/null; then sudo apt-get install -y python3-venv unzip tesseract-ocr poppler-utils >/dev/null 2>&1 || true
  else echo "(tip: sudo apt install python3-venv tesseract-ocr poppler-utils   - photos/scanned reports need them)"; fi
  [ -d .venv ] || python3 -m venv .venv
  . .venv/bin/activate
  pip install -q --upgrade pip
  pip install -q -r requirements.txt
  if [ -n "$RETRAIN" ] || [ ! -f model/xray/xray_model.onnx ]; then python -c "import torch, onnx" 2>/dev/null || { echo "Installing torch + onnx (large download, first time only) ..."; pip install -q torch torchvision onnx --index-url https://download.pytorch.org/whl/cpu || pip install -q torch torchvision onnx; }; fi
fi
PY="${PY:-python}"

# ---- find the picture folder and the two class folders ------------------------------------------------------------------
DATA="${XRAY_DATA:-}"
if [ -z "$DATA" ]; then for d in x-ray xray X-ray x_ray data/x-ray; do [ -d "$d" ] && DATA="$d" && break; done; fi
POS=""; NEG=""
if [ -n "$DATA" ] && [ -d "$DATA" ]; then
  for d in "$DATA"/*/; do n="$(basename "$d")"; l="$(echo "$n" | tr 'A-Z' 'a-z')"
    case "$l" in tuberculosis|tb|tb_positive|positive|abnormal) POS="$n";; normal|healthy|negative|normal_cxr|no_tb) NEG="$n";; esac
  done
fi

if [ -f model/xray/xray_model.onnx ] && [ -z "$RETRAIN" ]; then
  echo "X-ray model found in model/xray - using it (RETRAIN=1 bash run_all.sh trains again)."
  if [ ! -f model/xray/xray_ref.json ] && [ -n "$POS" ] && [ -n "$NEG" ]; then "$PY" scripts/make_xray_ref.py --data "$DATA" --out model/xray || true; fi
elif [ -n "$POS" ] && [ -n "$NEG" ]; then
  echo "Training the X-ray model on $DATA  (TB folder: $POS, normal folder: $NEG, $ARCH, $EPOCHS epochs). This can take hours on a CPU; progress is printed below."
  "$PY" scripts/train_xray.py --data "$DATA" --pos "$POS" --neg "$NEG" --arch "$ARCH" --epochs "$EPOCHS" --refit-all --out model/xray
  "$PY" scripts/make_xray_ref.py --data "$DATA" --out model/xray || echo "(xray_ref.json not made - the app still works)"
  echo "X-ray model ready. Honest test numbers are in model/xray/xray_report.json (not from the refit model)."
else
  echo "(No X-ray model and no picture folder found. Put pictures in ./x-ray/Normal and ./x-ray/Tuberculosis, or copy xray_model.onnx + xray_config.json into model/xray/. Clinical mode works without them.)"
fi
# ---- self-check: does the installed X-ray model load and answer? -------------------------------------------------------------
"$PY" - <<'PYEOF'
import sys, json, io
sys.path.insert(0, ".")
try:
    from tbscreen.modules import xray
    if not xray.available(): print("X-ray check: no model installed (clinical mode only)")
    else:
        import numpy as np
        from PIL import Image
        b = io.BytesIO(); Image.fromarray((np.random.default_rng(0).random((256, 256)) * 255).astype("uint8")).save(b, "PNG")
        r = xray.occlusion(b.getvalue()); cfg = json.load(open("model/xray/xray_config.json"))
        print(f"X-ray check: OK - model answers, heat map {len(r['heat'])}x{len(r['heat'])}, input {cfg.get('size')}px x {cfg.get('channels')} channel(s), cut-offs low {cfg.get('thr_low'):.3f} / high {cfg.get('thr_high'):.3f}")
except Exception as e: print("X-ray check FAILED:", type(e).__name__, e)
PYEOF
[ -n "$NO_START" ] && exit 0
# ---- SHARE=1: public link anyone can open (free Cloudflare quick tunnel, no account) ------------------------------------
if [ -n "$SHARE" ]; then
  # a public link must never be open: make sure there is an admin PIN and a staff PIN
  rnd() { "$PY" -c "import secrets;print(secrets.token_urlsafe(9))"; }
  [ -z "$TBSCREEN_PIN" ] && export TBSCREEN_PIN="$(rnd)" && GEN_ADMIN=1
  [ -z "$TBSCREEN_STAFF_PIN" ] && export TBSCREEN_STAFF_PIN="$(rnd)" && GEN_STAFF=1
  export TBSCREEN_TRUST_PROXY=1
  mkdir -p .tools
  if [ -n "$CLOUDFLARED" ]; then CF="$CLOUDFLARED"; elif command -v cloudflared >/dev/null 2>&1; then CF="$(command -v cloudflared)"; else
    CF=".tools/cloudflared"
    if [ ! -x "$CF" ]; then
      case "$(uname -m)" in aarch64|arm64) A=arm64;; *) A=amd64;; esac
      echo "Downloading cloudflared (about 40 MB, first time only) ..."
      curl -fL --retry 3 -o "$CF" "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-$A" || { echo "Could not download cloudflared. Check the internet, then run again."; rm -f "$CF"; exit 1; }
      chmod +x "$CF"
    fi
  fi
  LOG=".tools/tunnel.log"; : > "$LOG"
  "$CF" tunnel --url "http://localhost:$PORT" --no-autoupdate >"$LOG" 2>&1 &
  TPID=$!; trap 'kill $TPID 2>/dev/null' EXIT INT TERM
  URL=""; for _ in $(seq 1 45); do URL="$(grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' "$LOG" | head -1)"; [ -n "$URL" ] && break; kill -0 $TPID 2>/dev/null || break; sleep 1; done
  if [ -z "$URL" ]; then echo "Could not get a public link. Last lines of the tunnel log:"; tail -5 "$LOG"; exit 1; fi
  export PUBLIC_URL="$URL"
  echo; echo "=================================================================================="
  echo "  PUBLIC LINK (share this):  $URL"
  echo "  Admin PIN: $TBSCREEN_PIN        Staff PIN: $TBSCREEN_STAFF_PIN"
  echo "  Keep these PINs private. The link works only while this window stays open,"
  echo "  and it changes every time you start. Patient data is saved on THIS computer."
  echo "=================================================================================="
  "$PY" -m uvicorn app.main:app --host 127.0.0.1 --port "$PORT"
  exit $?
fi
echo; echo "TB TECH v2 is starting on http://localhost:$PORT   (Ctrl+C to stop)"
echo "(Want a public link for other people? Stop with Ctrl+C and run:  SHARE=1 bash run_all.sh)"
exec "$PY" -m uvicorn app.main:app --host 0.0.0.0 --port "$PORT"

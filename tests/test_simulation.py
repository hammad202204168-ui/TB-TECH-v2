"""Runs a small version of scripts/simulate_users.py (150 users) against a real server process. The full 1000-user run: python scripts/simulate_users.py --n 1000"""
import os, subprocess, sys, time, tempfile, socket
from pathlib import Path
import httpx
ROOT = Path(__file__).resolve().parent.parent


def test_150_simulated_users_no_failures():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    d = tempfile.mkdtemp(); env = dict(os.environ, TBSCREEN_DB=os.path.join(d, "sim.db"), PUBLIC_URL=f"http://127.0.0.1:{port}"); env.pop("TBSCREEN_PIN", None); env.pop("TBSCREEN_API_KEY", None)
    srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--log-level", "warning"], cwd=ROOT, env=env)
    try:
        for _ in range(60):
            try:
                httpx.get(f"http://127.0.0.1:{port}/api/info", timeout=2); break
            except Exception: time.sleep(.5)
        r = subprocess.run([sys.executable, "scripts/simulate_users.py", "--url", f"http://127.0.0.1:{port}", "--n", "150", "--seed", "11"], cwd=ROOT, capture_output=True, text=True, timeout=400)
        assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-500:]
    finally: srv.terminate()

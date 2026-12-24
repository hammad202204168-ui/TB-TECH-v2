"""TB TECH launcher: double-click TB-TECH.bat (Windows) or run `python launcher.py`.
First run: makes a private virtual environment in .venv and installs requirements.txt (a few minutes, needs internet once).
Every run: starts the server on 127.0.0.1, waits until it answers, opens your browser. Close the window (or Ctrl+C) to stop.

  --port N      port to use (default 8000; if busy, the next free one)      --no-browser   do not open the browser
  --no-venv     use the Python that runs this file (skip .venv)             --lan          listen on the network too (default: this computer only)
"""
import argparse, hashlib, os, signal, socket, subprocess, sys, time, urllib.request, webbrowser, venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
LOG = ROOT / "data" / "launcher.log"


def say(msg): print(f"[TB TECH] {msg}", flush=True)


def venv_python():
    return VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def req_hash():
    return hashlib.sha256((ROOT / "requirements.txt").read_bytes()).hexdigest()


def free_port(start, host="127.0.0.1"):
    for p in range(start, start + 50):
        with socket.socket() as s:
            if s.connect_ex((host, p)) != 0: return p            # nothing listening: free
    raise RuntimeError("no free port found")


def healthy(port, host="127.0.0.1", timeout=2):
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/api/health", timeout=timeout) as r: return r.status == 200 and b"ok" in r.read().lower()
    except Exception: return False


def ensure_env():
    py = venv_python(); stamp = VENV / ".requirements.sha256"
    if py.exists() and stamp.exists() and stamp.read_text().strip() == req_hash(): return str(py)
    if not py.exists():
        say("Creating a private Python environment (one time)...")
        venv.EnvBuilder(with_pip=True, clear=False).create(VENV)
    say("Installing the packages (one time, a few minutes; needs internet)...")
    r = subprocess.run([str(py), "-m", "pip", "install", "--disable-pip-version-check", "-r", str(ROOT / "requirements.txt")])
    if r.returncode: raise SystemExit("Installing the packages failed. Check the internet connection and run again.")
    stamp.write_text(req_hash()); return str(py)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8000); ap.add_argument("--no-browser", action="store_true"); ap.add_argument("--no-venv", action="store_true"); ap.add_argument("--lan", action="store_true")
    a = ap.parse_args(argv); os.chdir(ROOT)
    if sys.version_info < (3, 10): raise SystemExit("Python 3.10 or newer is needed (https://www.python.org/downloads/).")
    if healthy(a.port) and not a.lan:                                   # already running: just show it
        say(f"TB TECH is already running on port {a.port}."); 
        if not a.no_browser: webbrowser.open(f"http://127.0.0.1:{a.port}/")
        return 0
    py = sys.executable if a.no_venv else ensure_env()
    host = "0.0.0.0" if a.lan else "127.0.0.1"; port = free_port(a.port, "127.0.0.1")
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))     # a kill / service stop shuts the server down too
    LOG.parent.mkdir(exist_ok=True); env = dict(os.environ)
    say(f"Starting on http://127.0.0.1:{port}  (log: {LOG})")
    with open(LOG, "ab") as lf:
        proc = subprocess.Popen([py, "-m", "uvicorn", "app.main:app", "--host", host, "--port", str(port), "--no-server-header"], cwd=ROOT, env=env, stdout=lf, stderr=subprocess.STDOUT)
        try:
            t0 = time.time()
            while time.time() - t0 < 180:
                if proc.poll() is not None: raise SystemExit(f"The server stopped at start-up. See {LOG}")
                if healthy(port): break
                time.sleep(0.5)
            else:
                proc.terminate(); raise SystemExit(f"The server did not become ready in 3 minutes. See {LOG}")
            url = f"http://127.0.0.1:{port}/"; say(f"Ready: {url}   (close this window to stop)")
            if not a.no_browser: webbrowser.open(url)
            proc.wait()
        except KeyboardInterrupt:
            say("Stopping...")
        finally:
            if proc.poll() is None:
                proc.terminate()
                try: proc.wait(10)
                except subprocess.TimeoutExpired: proc.kill()
    return 0


if __name__ == "__main__":
    sys.exit(main())

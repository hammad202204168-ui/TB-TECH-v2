"""Test defaults: no network, no model downloads, no background indexing. Individual tests switch things on explicitly."""
import os
os.environ.setdefault("TBSCREEN_KB_AUTOLOAD", "0")      # do not index the knowledge base when the app starts
os.environ.setdefault("TBSCREEN_EMBED", "hash")         # offline embedder
os.environ.setdefault("TBSCREEN_VECTOR", "numpy")
os.environ.pop("ANTHROPIC_API_KEY", None)               # tests never call the real API
os.environ.pop("REDIS_URL", None)


import shutil, socket, subprocess, time
import pytest


@pytest.fixture(scope="session")
def redis_url(tmp_path_factory):
    """A real redis-server on a free port (skipped when the binary is not installed)."""
    exe = shutil.which("redis-server")
    if not exe: pytest.skip("redis-server not installed")
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    p = subprocess.Popen([exe, "--port", str(port), "--save", "", "--appendonly", "no", "--bind", "127.0.0.1", "--dir", str(tmp_path_factory.mktemp("redis"))], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        try: socket.create_connection(("127.0.0.1", port), 0.2).close(); break
        except OSError: time.sleep(0.1)
    else: p.kill(); pytest.skip("redis-server did not start")
    yield f"redis://127.0.0.1:{port}/0"
    p.terminate(); p.wait(5)


@pytest.fixture()
def with_redis(redis_url, monkeypatch):
    """REDIS_URL set, keys flushed before and after."""
    import redis as _r
    from tbscreen import kv
    monkeypatch.setenv("REDIS_URL", redis_url); kv.reset_for_tests(); _r.Redis.from_url(redis_url).flushall()
    yield redis_url
    _r.Redis.from_url(redis_url).flushall(); monkeypatch.delenv("REDIS_URL", raising=False); kv.reset_for_tests()

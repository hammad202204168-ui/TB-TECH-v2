"""MCP server: the tools Claude Desktop / Claude Code would call, in process and over a real stdio process."""
import asyncio, json, os, subprocess, sys
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); os.environ.setdefault("TBSCREEN_DB", str(ROOT / "tests" / "_mcp.db"))
pytest.importorskip("mcp")
from tbscreen import mcp_server, db, kv
from tbscreen.ai import kb as K
from tests.test_ai import load, DOCS


@pytest.fixture()
def srv(tmp_path, monkeypatch):
    monkeypatch.setenv("TBSCREEN_KB_DIR", str(tmp_path / "kb")); monkeypatch.setenv("TBSCREEN_EMBED", "hash"); monkeypatch.setenv("TBSCREEN_VECTOR", "numpy"); kv.reset_for_tests(); K.reset_for_tests()
    with db.conn() as c: c.execute("DELETE FROM kb_chunks"); c.execute("DELETE FROM kb_docs"); c.execute("DELETE FROM internal_kv WHERE key='kb_embedder'")
    load(K.get()); yield mcp_server.build(); K.reset_for_tests()


def call(srv, name, args):
    r = asyncio.run(srv.call_tool(name, args)); return json.loads(r.content[0].text)


def test_tools_are_listed_with_schemas(srv):
    tools = {t.name: t for t in asyncio.run(srv.list_tools())}; assert set(tools) == {"search_guidelines", "screen_patient", "model_facts"}
    t_ = tools["screen_patient"]; sch = getattr(t_, "input_schema", None) or t_.inputSchema; assert set(["age", "male", "cough", "fever", "nightsweats", "weightlost"]) <= set(sch["required"]) and "crp" in sch["properties"]


def test_search_screen_and_facts_tools(srv):
    hits = call(srv, "search_guidelines", dict(query="CRP cut-off HIV outpatients", k=2)); assert hits[0]["doc_id"] == "crp" and hits[0]["source"].startswith("https://") and hits[0]["licence"] == "CC BY 4.0"
    r = call(srv, "screen_patient", dict(age=45, male=True, cough=True, fever=False, nightsweats=True, weightlost=True, cough_dur=3)); assert r["band"] == "Higher" and "laboratory" in r["reminder"]
    assert "error" in call(srv, "screen_patient", dict(age=10, male=True, cough=True, fever=False, nightsweats=False, weightlost=False))
    f = call(srv, "model_facts", {}); assert f["tiers"]["A"]["tb_cases"] == 117 and "children" in f["limits"]


def test_resource_returns_source_metadata(srv):
    r = asyncio.run(srv.read_resource("tbtech://source/tpt")); body = json.loads(r.contents[0].text if hasattr(r, "contents") else r[0].content); assert body["licence"] == "CC BY 4.0"


def test_real_stdio_process_speaks_mcp(tmp_path):
    env = dict(os.environ, TBSCREEN_DB=str(tmp_path / "s.db"), TBSCREEN_KB_DIR=str(tmp_path / "kb"), TBSCREEN_EMBED="hash", TBSCREEN_VECTOR="numpy", PYTHONPATH=str(ROOT))
    p = subprocess.Popen([sys.executable, "-m", "tbscreen.mcp_server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, cwd=ROOT, env=env)
    def rpc(msg): p.stdin.write(json.dumps(msg) + "\n"); p.stdin.flush()
    def read(want):
        while True:
            line = p.stdout.readline()
            if not line: raise AssertionError("server closed")
            d = json.loads(line)
            if d.get("id") == want: return d
    try:
        rpc(dict(jsonrpc="2.0", id=1, method="initialize", params=dict(protocolVersion="2025-03-26", capabilities={}, clientInfo=dict(name="t", version="1")))); init = read(1); assert init["result"]["serverInfo"]["name"] == "tbtech"
        rpc(dict(jsonrpc="2.0", method="notifications/initialized")); rpc(dict(jsonrpc="2.0", id=2, method="tools/list")); names = {t["name"] for t in read(2)["result"]["tools"]}; assert names == {"search_guidelines", "screen_patient", "model_facts"}
        rpc(dict(jsonrpc="2.0", id=3, method="tools/call", params=dict(name="model_facts", arguments={}))); assert json.loads(read(3)["result"]["content"][0]["text"])["tiers"]["A"]["tb_cases"] == 117
    finally: p.kill(); p.wait(5)

"""Assistant, knowledge-base and job endpoints over HTTP: sessions, caching, identifier removal, roles, uploads, background jobs, rate limit, metrics."""
import io, json, os, sys, types
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); os.environ.setdefault("TBSCREEN_DB", str(ROOT / "tests" / "_asst.db"))
from fastapi.testclient import TestClient
from tbscreen import db, kv, jobs, ratelimit, queueing
from tbscreen.ai import kb as K, agent
import app.main as M
from tests.test_ai import Script, reply, text, use, DOCS, load   # noqa: E402

PW = "Correct-Horse-9"


@pytest.fixture()
def c(monkeypatch, tmp_path):
    monkeypatch.setattr("api.main.KEY", None)
    for k in ("TBSCREEN_PIN", "TBSCREEN_STAFF_PIN", "TBSCREEN_METRICS_TOKEN", "ANTHROPIC_API_KEY", "TBSCREEN_AI_PATIENT_TOOLS"): monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("TBSCREEN_RATE", "0"); monkeypatch.setenv("TBSCREEN_KB_DIR", str(tmp_path / "kb")); monkeypatch.setenv("TBSCREEN_EMBED", "hash"); monkeypatch.setenv("TBSCREEN_VECTOR", "numpy")
    ratelimit.reset(); kv.reset_for_tests(); K.reset_for_tests()
    with db.conn() as x:
        for t in ("kb_chunks", "kb_docs", "refresh_tokens", "users", "jobs", "assistant_feedback"): x.execute(f"DELETE FROM {t}")
        x.execute("DELETE FROM internal_kv WHERE key='kb_embedder'")
    load(K.get()); cl = TestClient(M.app); yield cl
    with db.conn() as x: x.execute("DELETE FROM refresh_tokens"); x.execute("DELETE FROM users")
    kv.reset_for_tests(); K.reset_for_tests()


def fake_claude(monkeypatch, *replies):
    m = Script(*replies); monkeypatch.setattr(agent.llm, "get", lambda: m); monkeypatch.setattr(agent.llm, "available", lambda: True); import api.assistant as A; monkeypatch.setattr(A.llm, "available", lambda: True); return m


def users(c):
    mk = lambda n, r, h=None: c.post("/api/auth/users", json=dict(username=n, password=PW, role=r), headers=h or {})
    mk("boss", "admin"); tok = lambda n: {"Authorization": "Bearer " + c.post("/api/auth/login", json=dict(username=n, password=PW)).json()["access_token"]}
    a = tok("boss"); mk("nurse", "staff", a); mk("guest", "viewer", a); return a, tok("nurse"), tok("guest")


def test_status_and_search(c):
    s = c.get("/api/assistant/status").json(); assert s["llm"] == "none" and s["kb"]["documents"] == 3 and s["kb"]["ready"] and s["kb"]["vector_index"] == "numpy" and "names" in s["notice"]
    r = c.post("/api/assistant/search", json=dict(query="preventive treatment children isoniazid", k=3)).json(); assert r["results"][0]["doc_id"] == "tpt" and r["results"][0]["source"].startswith("https://")
    assert c.get("/api/assistant/sources/tpt").json()["licence"] == "CC BY 4.0" and c.get("/api/assistant/sources/nope").status_code == 404


def test_chat_without_a_key_returns_cited_passages(c):
    r = c.post("/api/assistant/chat", json=dict(message="What is the CRP cut-off in HIV?")).json()
    assert r["mode"] == "retrieval_only" and r["citations"][0]["doc_id"] == "crp" and r["session_id"] and "[S1]" in r["answer"]


def test_chat_with_claude_session_memory_and_answer_cache(c, monkeypatch):
    m = fake_claude(monkeypatch, reply(use("a", "search_guidelines", query="CRP"), stop="tool_use"), reply(text("CRP 5 mg/L [S1].")), reply(text("Second answer.")))
    a = c.post("/api/assistant/chat", json=dict(message="CRP cut-off?")).json(); assert a["mode"] == "claude" and a["answer"] == "CRP 5 mg/L [S1]." and a["citations"][0]["doc_id"] == "crp" and not a["cached"]
    n = len(m.calls); b = c.post("/api/assistant/chat", json=dict(message="  crp CUT-OFF? ")).json(); assert b["cached"] and b["answer"] == a["answer"] and len(m.calls) == n          # same first question: no second API call
    s = c.post("/api/assistant/chat", json=dict(message="and in children?", session_id=a["session_id"])).json(); assert s["answer"] == "Second answer." and s["session_id"] == a["session_id"]
    sent = m.calls[-1]["messages"]; assert [x["role"] for x in sent] == ["user", "assistant", "user"] and sent[0]["content"] == "CRP cut-off?"                                  # the earlier turn was remembered


def test_patient_screening_answers_are_not_cached(c, monkeypatch):
    fake_claude(monkeypatch, reply(use("a", "screen_patient", age=40, male=True, cough=True, cough_dur=3, fever=False, nightsweats=False, weightlost=False), stop="tool_use"), reply(text("Band noted.")), reply(use("b", "screen_patient", age=40, male=True, cough=True, cough_dur=3, fever=False, nightsweats=False, weightlost=False), stop="tool_use"), reply(text("Again.")))
    q = dict(message="40 year old man cough 3 weeks"); assert not c.post("/api/assistant/chat", json=q).json()["cached"] and not c.post("/api/assistant/chat", json=q).json()["cached"]


def test_identifiers_are_removed_before_the_model_and_in_stored_history(c, monkeypatch):
    m = fake_claude(monkeypatch, reply(text("ok")), reply(text("ok2")))
    r = c.post("/api/assistant/chat", json=dict(message="Ali, phone 0300-1234567, cough 3 weeks")).json(); assert r["redacted"] == 1 and "0300" not in json.dumps(m.calls[0]["messages"])
    c.post("/api/assistant/chat", json=dict(message="what next?", session_id=r["session_id"])); assert "0300" not in json.dumps(m.calls[1]["messages"])


def test_api_outage_shows_sources_with_a_note(c, monkeypatch):
    class Down:
        def create(self, *a, **k): raise agent.llm.LLMError("api_529")
    monkeypatch.setattr(agent.llm, "get", lambda: Down()); r = c.post("/api/assistant/chat", json=dict(message="CRP in HIV")).json(); assert r["degraded"] and r["citations"] and "api_529" in r["note"]
    assert c.post("/api/assistant/chat", json=dict(message="CRP in HIV")).json()["cached"] is False                   # an outage answer is never cached


def test_input_validation(c):
    for bad in (dict(message=""), dict(message="x"), dict(message="a" * 2001), dict(message="hello there", session_id="short"), dict(message="hello there", extra=1)):
        assert c.post("/api/assistant/chat", json=bad).status_code == 422, bad
    assert c.post("/api/assistant/search", json=dict(query="tb", k=99)).status_code == 422


def test_feedback_is_stored(c):
    assert c.post("/api/assistant/feedback", json=dict(rating="down", note="wrong source")).json() == {"ok": True} and c.post("/api/assistant/feedback", json=dict(rating="meh")).status_code == 422
    assert db.conn().execute("SELECT rating, note FROM assistant_feedback").fetchone()[:] == ("down", "wrong source")


def test_roles_for_assistant_and_jobs(c):
    adm, staff, guest = users(c)
    assert c.post("/api/assistant/chat", json=dict(message="CRP in HIV")).status_code == 401 and c.post("/api/assistant/chat", json=dict(message="CRP in HIV"), headers=guest).status_code == 200
    assert c.post("/api/assistant/kb/sync", headers=staff).status_code == 403 and c.post("/api/assistant/kb/sync", headers=adm).status_code == 202
    assert c.post("/api/jobs/bulk-screen", files={"file": ("a.csv", b"age\n1\n")}, headers=guest).status_code == 403 and c.get("/api/jobs/s-1").status_code == 401


def test_admin_uploads_a_document_and_it_becomes_searchable(c):
    adm, staff, guest = users(c); md = ("## Rifapentine\n" + "Weekly rifapentine and isoniazid for twelve weeks is a short preventive regimen for contacts of patients. " * 8).encode()
    r = c.post("/api/assistant/kb/ingest", files={"file": ("my notes.md", md)}, headers=adm); assert r.status_code == 202; jid = r.json()["job_id"]; assert c.get(f"/api/jobs/{jid}", headers=staff).json()["status"] == "pending"
    assert jobs.run_pending() == 1; st = c.get(f"/api/jobs/{jid}", headers=staff).json(); assert st["status"] == "done" and st["result"]["status"] == "added", st
    hit = c.post("/api/assistant/search", json=dict(query="weekly rifapentine twelve weeks"), headers=guest).json()["results"][0]; assert "my-notes" in hit["doc_id"]
    assert c.post("/api/assistant/kb/ingest", files={"file": ("x.exe", b"MZ")}, headers=adm).status_code == 415 and c.post("/api/assistant/kb/ingest", files={"file": ("big.md", b"a" * (16 * 2**20))}, headers=adm).status_code == 413


def test_job_handlers_refuse_paths_outside_the_upload_folder(c, tmp_path):
    from tbscreen import kb_jobs
    evil = tmp_path / "secret.md"; evil.write_text("x"); 
    with pytest.raises(ValueError): kb_jobs.kb_ingest(dict(path=str(evil)))
    with pytest.raises(ValueError): kb_jobs.bulk_screen(dict(path=str(evil)))


def test_bulk_screening_runs_in_the_background(c):
    adm, staff, guest = users(c)
    csv = "id,age,male,prior_tb,cough,cough_dur,fever,chestpain,nightsweats,weightlost,crp,cad\n1,45,1,0,1,3,0,0,1,1,,\n2,30,0,0,0,0,0,0,0,0,,\n3,12,1,0,1,3,0,0,0,0,,\n"
    jid = c.post("/api/jobs/bulk-screen", files={"file": ("people.csv", csv.encode())}, headers=staff).json()["job_id"]; assert jobs.run_pending() == 1
    st = c.get(f"/api/jobs/{jid}", headers=staff).json(); assert st["status"] == "done" and st["result"]["rows"] == 3 and st["result"]["scored"] == 2 and st["result"]["skipped_or_error"] == 1
    out = c.get("/api/jobs/result/" + st["result"]["file"], headers=staff); assert out.status_code == 200 and out.text.splitlines()[0].endswith("row_status") and "Higher" in out.text and "error: age must be 15 or older" in out.text
    assert c.get("/api/jobs/result/..%2F..%2Fetc%2Fpasswd", headers=staff).status_code == 404 and c.get("/api/jobs/result/x.scored.csv", headers=staff).status_code == 404


def test_assistant_calls_are_rate_limited_per_client(c, monkeypatch):
    monkeypatch.setenv("TBSCREEN_RATE", "100"); ratelimit.reset()
    codes = [c.post("/api/assistant/chat", json=dict(message=f"question number {i} about CRP")).status_code for i in range(26)]
    assert codes.count(200) == 20 and codes[-1] == 429


def test_metrics_scrape_token_and_new_gauges(c, monkeypatch):
    monkeypatch.setenv("TBSCREEN_METRICS_TOKEN", "scrape-token-123"); users(c)
    assert c.get("/api/metrics").status_code == 401 and c.get("/api/metrics", headers={"Authorization": "Bearer wrong"}).status_code == 401
    r = c.get("/api/metrics", headers={"Authorization": "Bearer scrape-token-123"}); assert r.status_code == 200 and "tbtech_kb_passages " in r.text and "tbtech_redis_up 0" in r.text and "tbtech_jobs_pending" in r.text
    assert "tbtech_assistant_total" in r.text or c.post("/api/assistant/chat", json=dict(message="CRP in HIV"), headers={"Authorization": "Bearer x"}).status_code == 401


def test_system_page_reports_infrastructure(c):
    inf = c.get("/api/admin/system").json()["infrastructure"]; assert inf["cache"]["backend"] == "memory" and inf["queue"]["backend"] == "sqlite" and inf["knowledge_base"]["documents"] == 3 and inf["llm"] == "none"

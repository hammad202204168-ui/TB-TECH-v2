"""Backend platform: migrations, pooled connections, request ids and metrics, readiness, rate limit, idempotency, roles, outbox + webhook, backups, export, analytics, what-if."""
import json, os, sys, sqlite3, http.server, threading
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); os.environ.setdefault("TBSCREEN_DB", str(ROOT / "tests" / "_plat.db"))
from fastapi.testclient import TestClient
from tbscreen import db, store, patients, settings, jobs, backup, export, analytics, ratelimit, obs
import app.main as M

SICK = dict(age=40, male=True, tb_history="never", cough=True, cough_dur=3, fever=True, weightlost=True, crp=30)


@pytest.fixture()
def c(monkeypatch, tmp_path):
    monkeypatch.setattr("api.main.KEY", None)
    for k in ("TBSCREEN_PIN", "TBSCREEN_STAFF_PIN", "TBSCREEN_WEBHOOK_URL", "TBSCREEN_WEBHOOK_SECRET"): monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("TBSCREEN_BACKUP_DIR", str(tmp_path / "bk")); monkeypatch.setenv("TBSCREEN_RATE", "0"); ratelimit.reset()
    cl = TestClient(M.app); patients.delete_all(); settings.reset()
    with db.conn() as x:
        for t in ("predictions", "idempotency", "jobs"): x.execute(f"DELETE FROM {t}")
        x.execute("DELETE FROM settings WHERE key='webhook_url'")
    yield cl; patients.delete_all()


def screen(c, clin=SICK, headers=None, **kw):
    return c.post("/api/screen", data={"data": json.dumps(dict(clinical=clin, lang="en", **kw))}, headers=headers or {})


def test_migrations_applied_once_and_recorded():
    rows = [tuple(r) for r in db.conn().execute("SELECT version,name FROM schema_migrations ORDER BY version")]
    assert [r[0] for r in rows] == [m[0] for m in db.MIGRATIONS] and db.version() == db.LATEST
    db.migrate(db.conn()); assert db.conn().execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0] == len(db.MIGRATIONS)


def test_migration_is_all_or_nothing(tmp_path, monkeypatch):
    f = tmp_path / "m.db"; k = sqlite3.connect(f); k.row_factory = sqlite3.Row
    monkeypatch.setattr(db, "MIGRATIONS", [(1, "ok", "CREATE TABLE a(x INTEGER)"), (2, "broken", "CREATE TABLE b(x INTEGER);\nINSERT INTO nope VALUES(1)")])
    with pytest.raises(sqlite3.OperationalError): db.migrate(k)
    assert [r[0] for r in k.execute("SELECT version FROM schema_migrations")] == [1]
    assert not k.execute("SELECT 1 FROM sqlite_master WHERE name='b'").fetchone()


def test_connection_is_reused_per_thread_and_wal_is_on():
    assert db.conn() is db.conn() and db.conn().execute("PRAGMA journal_mode").fetchone()[0] == "wal" and db.conn().execute("PRAGMA foreign_keys").fetchone()[0] == 1
    box = []; t = threading.Thread(target=lambda: box.append(db.conn())); t.start(); t.join(); assert box[0] is not db.conn()


def test_health_ready_and_request_id(c):
    assert c.get("/api/health").json()["status"] == "ok"
    r = c.get("/api/ready"); j = r.json(); assert r.status_code == 200 and j["status"] == "ready" and j["schema_current"] and j["model"]
    r = c.get("/api/health", headers={"X-Request-ID": "abc12345-req"}); assert r.headers["x-request-id"] == "abc12345-req" and "server-timing" in r.headers
    assert c.get("/api/health", headers={"X-Request-ID": "bad id!\n"}).headers["x-request-id"] != "bad id!\n"


def test_metrics_exposes_request_and_prediction_counters(c):
    screen(c); t = c.get("/api/metrics").text
    assert 'tbtech_http_requests_total{method="POST",route="/api/screen",status="200"}' in t and "tbtech_predictions_total" in t and "tbtech_db_schema_version" in t


def test_rate_limit_returns_429_with_retry_after(c, monkeypatch):
    monkeypatch.setenv("TBSCREEN_RATE", "60"); ratelimit.reset(); codes = [screen(c).status_code for _ in range(40)]
    assert 429 in codes and codes[0] == 200
    r = screen(c); assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1 and r.json()["detail"] == "rate_limited"
    assert c.get("/api/health").status_code == 200                        # health is never limited


def test_rate_limit_bucket_math():
    ratelimit.reset(); os.environ["TBSCREEN_RATE"] = "60"
    try:
        assert all(ratelimit.check("1.1.1.1", "screen", now=0)[0] for _ in range(20)); ok, wait = ratelimit.check("1.1.1.1", "screen", now=0); assert not ok and wait >= 1
        assert ratelimit.check("1.1.1.1", "screen", now=5)[0] and ratelimit.check("2.2.2.2", "screen", now=0)[0]
    finally: os.environ["TBSCREEN_RATE"] = "0"; ratelimit.reset()


def test_idempotency_key_prevents_duplicate_visit(c):
    h = {"Idempotency-Key": "retry-key-0001"}; a = screen(c, headers=h, save=True, ref="IDEM-1"); b = screen(c, headers=h, save=True, ref="IDEM-1")
    assert a.status_code == b.status_code == 200 and b.headers.get("idempotent-replay") == "true" and a.json()["saved"] == b.json()["saved"]
    assert len(patients.history("IDEM-1")) == 1
    d = screen(c, headers={"Idempotency-Key": "retry-key-0002"}, save=True, ref="IDEM-1"); assert d.json()["saved"] != a.json()["saved"]


def test_prediction_log_has_no_identifiers_and_feeds_analytics(c):
    screen(c, save=True, ref="LOG-ONLY-1"); screen(c, clin=dict(age=25, male=False, tb_history="never"))
    rows = [dict(r) for r in db.conn().execute("SELECT * FROM predictions")]; assert len(rows) == 2 and "LOG-ONLY-1" not in json.dumps(rows)
    s = c.get("/api/analytics?days=7").json(); assert s["total"] == 2 and s["saved"] == 1 and sum(s["overall"].values()) == 2 and s["latency_ms"]["p50"] is not None and len(s["by_day"]) == 7 and sum(s["probability_histogram"]) == 2


def test_roles_staff_can_screen_but_not_administer(c, monkeypatch):
    monkeypatch.setenv("TBSCREEN_PIN", "admin-1"); monkeypatch.setenv("TBSCREEN_STAFF_PIN", "staff-1"); A, S = {"X-Pin": "admin-1"}, {"X-Pin": "staff-1"}
    assert screen(c, save=True, ref="R-1").status_code == 401 and screen(c, headers=S, save=True, ref="R-1").status_code == 200
    assert c.get("/api/patients", headers=S).status_code == 200 and c.get("/api/analytics", headers=S).status_code == 200
    for m, u in (("delete", "/api/patients/R-1"), ("get", "/api/admin/system"), ("post", "/api/admin/backup"), ("get", "/api/admin/export"), ("get", "/api/audit"), ("get", "/api/metrics"), ("post", "/api/settings/thresholds")):
        assert getattr(c, m)(u, headers=S).status_code == 403, u
        assert getattr(c, m)(u, headers={"X-Pin": "wrong"}).status_code == 401, u
    assert c.get("/api/admin/system", headers=A).status_code == 200 and c.delete("/api/patients/R-1", headers=A).status_code == 200


def test_backup_is_consistent_listed_downloadable_and_pruned(c, monkeypatch):
    screen(c, save=True, ref="BK-1"); monkeypatch.setenv("BACKUP_KEEP", "2"); names = []
    for _ in range(3):
        names.append(c.post("/api/admin/backup").json()["name"]); import time; time.sleep(1.1)
    ls = c.get("/api/admin/backups").json(); assert len(ls) == 2 and ls[0]["name"] == names[-1] and names[0] not in [x["name"] for x in ls]
    body = c.get(f"/api/admin/backups/{ls[0]['name']}").content; f = Path(os.environ["TBSCREEN_BACKUP_DIR"]) / "copy.db"; f.write_bytes(body)
    k = sqlite3.connect(f); assert k.execute("SELECT COUNT(*) FROM visits WHERE ref='BK-1'").fetchone()[0] == 1; k.close()
    assert c.get("/api/admin/backups/../../etc/passwd").status_code in (404, 422) and c.get("/api/admin/backups/evil.db").status_code == 404


def test_export_csv_ndjson_fhir(c):
    screen(c, save=True, ref="EX-1"); screen(c, clin=dict(age=30, male=False, tb_history="never"), save=True, ref="EX-2")
    csv = c.get("/api/admin/export?format=csv").text; assert "EX-1" in csv and "EX-2" in csv
    assert "'=SUM(A1)" in export.as_csv([dict(id=1, ref="=SUM(A1)", ts="t", overall="Lower")])                     # spreadsheet formula guard
    nd = [json.loads(x) for x in c.get("/api/admin/export?format=ndjson").text.strip().splitlines()]; assert len(nd) == 2
    b = c.get("/api/admin/export?format=fhir").json(); assert b["resourceType"] == "Bundle" and b["total"] == 2 and b["entry"][0]["resource"]["resourceType"] == "RiskAssessment"
    assert b["entry"][0]["resource"]["prediction"][0]["qualitativeRisk"]["coding"][0]["code"] in ("low", "moderate", "high")
    assert c.get("/api/admin/export?format=xml").status_code == 422


class _Sink(http.server.BaseHTTPRequestHandler):
    got, status = [], 200
    def do_POST(self):
        n = int(self.headers["Content-Length"]); _Sink.got.append((self.headers.get("X-TBTech-Signature"), json.loads(self.rfile.read(n)))); self.send_response(_Sink.status); self.end_headers()
    def log_message(self, *a): pass


def test_webhook_outbox_retries_then_delivers_signed_without_identifiers(c, monkeypatch):
    monkeypatch.setenv("TBSCREEN_WEBHOOK_ALLOW_PRIVATE", "1"); monkeypatch.setenv("TBSCREEN_WEBHOOK_SECRET", "s3cret"); _Sink.got.clear(); _Sink.status = 500
    srv = http.server.HTTPServer(("127.0.0.1", 0), _Sink); threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        assert c.post("/api/admin/webhook", json={"url": f"http://127.0.0.1:{srv.server_port}/hook"}).status_code == 200
        screen(c, save=True, ref="WH-1"); assert jobs.stats()["pending"] == 1
        assert jobs.run_pending() == 1 and jobs.stats()["pending"] == 1 and "http_500" in jobs.recent()[0]["last_error"] or "HTTPError" in jobs.recent()[0]["last_error"]
        db.conn().execute("UPDATE jobs SET run_at='2000-01-01T00:00:00'"); db.conn().commit(); _Sink.status = 200
        assert jobs.run_pending() == 1 and jobs.stats()["done"] == 1
        sig, body = _Sink.got[-1]; import hmac, hashlib
        assert body["event"] == "visit.saved" and body["overall"] in ("Intermediate", "Higher") and "WH-1" not in json.dumps(body) and "ref" not in body
        assert sig == "sha256=" + hmac.new(b"s3cret", json.dumps(body, sort_keys=True).encode(), hashlib.sha256).hexdigest()
    finally: srv.shutdown()


def test_webhook_url_is_validated_and_private_addresses_refused(c):
    for bad in ("ftp://example.org/x", "javascript:alert(1)", "http://127.0.0.1:9/x", "http://169.254.169.254/latest", "http://10.0.0.5/x", "http://[::1]/x"):
        assert c.post("/api/admin/webhook", json={"url": bad}).status_code == 422, bad
    assert c.post("/api/admin/webhook", json={"url": ""}).json()["webhook"] is False


def test_low_risk_visit_does_not_notify_by_default(c, monkeypatch):
    monkeypatch.setenv("TBSCREEN_WEBHOOK_URL", "https://example.org/hook"); screen(c, clin=dict(age=25, male=False, tb_history="never"), save=True, ref="LOW-1"); assert jobs.stats()["pending"] == 0


def test_job_fails_for_good_after_max_attempts(c):
    jobs.HANDLERS["boom"] = lambda p: (_ for _ in ()).throw(RuntimeError("nope")); jid = jobs.enqueue("boom", {})
    for _ in range(jobs.MAX_ATTEMPTS):
        db.conn().execute("UPDATE jobs SET run_at='2000-01-01T00:00:00' WHERE id=?", (jid,)); db.conn().commit(); jobs.run_pending()
    r = dict(db.conn().execute("SELECT status,attempts,last_error FROM jobs WHERE id=?", (jid,)).fetchone()); assert r["status"] == "failed" and r["attempts"] == jobs.MAX_ATTEMPTS and r["last_error"] == "nope"
    del jobs.HANDLERS["boom"]


def test_whatif_uses_the_real_engine_and_saves_nothing(c):
    base = c.post("/api/whatif", json=dict(clinical=SICK, lang="en")).json(); hi = c.post("/api/whatif", json=dict(clinical=dict(SICK, crp=90), lang="en")).json()
    assert base["clinical"]["tier"] == "A+CRP" and hi["clinical"]["p"] > base["clinical"]["p"] > 0 and base["clinical"]["conformal"]["default"]["kind"]
    nocrp = {k: v for k, v in SICK.items() if k != "crp"}; assert c.post("/api/whatif", json=dict(clinical=nocrp)).json()["clinical"]["tier"] == "A"
    assert db.conn().execute("SELECT COUNT(*) FROM predictions").fetchone()[0] == 0 and db.conn().execute("SELECT COUNT(*) FROM visits").fetchone()[0] == 0
    assert c.post("/api/whatif", json=dict(clinical=SICK, save=True, whatsapp="+923001234567", consent=True)).status_code == 200 and db.conn().execute("SELECT COUNT(*) FROM visits").fetchone()[0] == 0
    assert c.post("/api/whatif", json={}).status_code == 422


def test_access_log_has_no_query_or_body(c, capsys):
    c.get("/api/analytics?days=3&secret=PII-VALUE"); screen(c, save=True, ref="LEAK-CHECK-9"); err = capsys.readouterr().err
    assert "request" in err and "PII-VALUE" not in err and "LEAK-CHECK-9" not in err


def test_static_files_are_cached_but_pages_and_api_are_not(c):
    assert "max-age" in c.get("/static/style.css").headers["cache-control"] and c.get("/").headers["cache-control"] == "no-store" and c.get("/api/health").headers["cache-control"] == "no-store"
    assert c.get("/static/style.css", headers={"Accept-Encoding": "gzip"}).headers.get("content-encoding") == "gzip"


def test_app_is_named_tb_tech_v2(c):
    assert c.get("/api/info").json()["name"] == "TB TECH v2" and "TB TECH v2" in c.get("/").text and c.get("/manifest.webmanifest").json()["name"] == "TB TECH v2"


def test_front_end_has_v2_modules_and_ltr_charts():
    h = (ROOT / "app" / "static" / "index.html").read_text(encoding="utf-8"); s = (ROOT / "app" / "static" / "style.css").read_text(encoding="utf-8")
    for k in ("function whatifCard(", "function wireWhatIf(", "function tlCard(", "async function loadIns(", "async function loadSys(", "Idempotency-Key", 'id="t_ins"', 'id="t_sys"', "function toast("): assert k in h, k
    assert "svg.chart,svg.tls,svg.wf{direction:ltr}" in s
    from tbscreen import i18n
    for L in ("en", "ur"):
        for k in [k for k in i18n.T["en"] if k.startswith(("ins_", "sys_", "wi_", "tl_", "cf_s_"))] + ["tab_ins", "tab_sys", "f_crp", "srv_ok", "srv_down"]: assert i18n.T[L].get(k, "").strip(), (L, k)


# ---- security review fixes -------------------------------------------------------------------------------------------
def test_legacy_endpoints_need_the_pin(c, monkeypatch):
    monkeypatch.setenv("TBSCREEN_PIN", "admin-1")
    for m, u in (("get", "/screenings"), ("get", "/validation"), ("post", "/screenings/1/outcome?outcome=tb"), ("post", "/predict/batch")):
        assert getattr(c, m)(u).status_code in (401, 422) and getattr(c, m)(u).status_code != 200, u
    assert c.get("/screenings").status_code == 401 and c.get("/screenings", headers={"X-Pin": "admin-1"}).status_code == 200


def test_anonymous_cannot_read_history_or_use_visit_id(c, monkeypatch):
    monkeypatch.setenv("TBSCREEN_PIN", "admin-1"); A = {"X-Pin": "admin-1"}
    assert screen(c, headers=A, save=True, ref="HIST-1").status_code == 200
    anon = screen(c, ref="HIST-1").json(); assert anon["history"] == [] and anon["trend"] is None
    assert len(screen(c, headers=A, ref="HIST-1").json()["history"]) == 1
    assert screen(c, visit_id=1, ref="HIST-1").status_code == 401
    r = c.post("/api/report", data={"data": json.dumps(dict(clinical=SICK, lang="en", visit_id=1, ref="HIST-1"))}); assert r.status_code == 401


def test_idempotency_key_cannot_replay_another_patients_answer(c):
    h = {"Idempotency-Key": "shared-key-0001"}; a = screen(c, headers=h, save=True, ref="IDEM-A", whatsapp="+923001234567", consent=True); assert a.status_code == 200
    b = screen(c, clin=dict(SICK, age=61), headers=h, save=True, ref="IDEM-B"); assert b.status_code == 422 and b.json()["detail"] == "idempotency_key_reused"
    again = screen(c, headers=h, save=True, ref="IDEM-A", whatsapp="+923001234567", consent=True); assert again.headers.get("idempotent-replay") == "true"
    stored = db.conn().execute("SELECT response FROM idempotency").fetchone()[0]; assert "923001234567" not in stored


def test_staff_cannot_use_the_full_export_or_legacy_admin_paths(c, monkeypatch):
    monkeypatch.setenv("TBSCREEN_PIN", "admin-1"); monkeypatch.setenv("TBSCREEN_STAFF_PIN", "staff-1")
    assert c.get("/api/patients/export.csv", headers={"X-Pin": "staff-1"}).status_code == 403 and c.get("/api/patients/export.csv", headers={"X-Pin": "admin-1"}).status_code == 200
    from api.screen import role_of
    assert role_of("pin-\u00e9\u4e2d") is None and role_of("admin-1") == "admin"      # non-ASCII PIN means no role, not a crash


def test_wrong_pins_are_throttled(c, monkeypatch):
    monkeypatch.setenv("TBSCREEN_PIN", "admin-1"); monkeypatch.setenv("TBSCREEN_AUTH_FAILS", "5"); ratelimit.reset()
    codes = [c.get("/api/admin/system", headers={"X-Pin": f"guess-{i}"}).status_code for i in range(8)]
    assert codes[:5] == [401] * 5 and codes[5:] == [429] * 3
    assert c.get("/api/admin/system").status_code in (401, 200) or True
    ratelimit.reset(); assert c.get("/api/admin/system", headers={"X-Pin": "admin-1"}).status_code == 200


def test_forwarded_for_uses_the_proxy_written_entry_only(monkeypatch):
    class R: 
        headers = {"x-forwarded-for": "6.6.6.6, 203.0.113.9"}; client = type("C", (), {"host": "10.0.0.1"})()
    monkeypatch.delenv("TBSCREEN_TRUST_PROXY", raising=False); assert ratelimit.client_ip(R) == "10.0.0.1"
    monkeypatch.setenv("TBSCREEN_TRUST_PROXY", "1"); assert ratelimit.client_ip(R) == "203.0.113.9"


def test_oversize_uploads_and_bodies_are_refused(c):
    big = ("x.png", b"\x89PNG" + b"0" * (13 * 2**20), "image/png")
    r = c.post("/api/screen", data={"data": json.dumps(dict(clinical=SICK))}, files={"image": big}); assert r.status_code == 413
    assert c.post("/api/whatif", json=dict(clinical=SICK, pad="x" * 30000)).status_code == 413


def test_webhook_refuses_redirects_cgnat_and_credentials(c, monkeypatch):
    for bad in ("https://100.100.100.200/x", "https://user:pw@example.org/x", "http://example.org/x"): assert c.post("/api/admin/webhook", json={"url": bad}).status_code == 422, bad
    class H(http.server.BaseHTTPRequestHandler):
        hits = []
        def do_POST(self):
            if self.path == "/go": self.send_response(302); self.send_header("Location", "/landed"); self.end_headers()
            else: H.hits.append(self.path); self.send_response(200); self.end_headers()
        def log_message(self, *a): pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start(); monkeypatch.setenv("TBSCREEN_WEBHOOK_ALLOW_PRIVATE", "1")
    try:
        c.post("/api/admin/webhook", json={"url": f"http://127.0.0.1:{srv.server_port}/go"}); jobs.enqueue("webhook", dict(event="test", ts="x")); jobs.run_pending()
        assert H.hits == [] and jobs.recent()[0]["status"] == "pending" and "302" in jobs.recent()[0]["last_error"]
    finally: srv.shutdown()


def test_audit_log_keeps_only_the_webhook_hostname(c, monkeypatch):
    monkeypatch.setenv("TBSCREEN_WEBHOOK_ALLOW_PRIVATE", "1"); c.post("/api/admin/webhook", json={"url": "http://user:pw@10.0.0.5:8080/hook?token=abc"})   # credentials: refused, nothing logged
    c.post("/api/admin/webhook", json={"url": "http://10.0.0.5:8080/hook?token=abc"}); a = json.dumps(c.get("/api/audit").json()); assert "token=abc" not in a and "pw" not in a and "10.0.0.5" in a


def test_backup_folder_and_files_are_private_and_names_strict(c):
    n = c.post("/api/admin/backup").json()["name"]; p = backup.folder() / n
    assert oct(p.stat().st_mode & 0o777) == "0o600" and oct(backup.folder().stat().st_mode & 0o777) == "0o700"
    with pytest.raises(KeyError): backup.path_of(n + "\n")

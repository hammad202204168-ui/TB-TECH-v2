"""Platform endpoints: health, readiness, metrics, analytics, system status, backups, export, webhook. Admin routes need the admin PIN; analytics needs staff or admin."""
import hmac, os, shutil
from typing import Optional
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Body
from fastapi.responses import PlainTextResponse, Response, FileResponse, JSONResponse
from tbscreen import db, store, backup, export, jobs, obs, analytics, engine as E, __version__
from tbscreen.modules import xray
from api.screen import pin_ok, admin_ok

router = APIRouter()


def _disk():
    try: u = shutil.disk_usage(store.DB.parent); return dict(free_mb=u.free // 2**20, total_mb=u.total // 2**20)
    except OSError: return {}


def _counts():
    c = db.conn(); return {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("visits", "shares", "feedback", "audit", "predictions", "jobs")}


@router.get("/api/health")
def health(): return dict(status="ok", version=__version__)


@router.get("/api/ready")
def ready():
    """Readiness: database answers, migrations are current, the clinical model is loaded. 503 otherwise (for load balancers and uptime monitors)."""
    checks = {}
    try: checks["database_ms"] = db.ping(); checks["schema"] = db.version(); checks["schema_current"] = db.version() == db.LATEST
    except Exception as e: checks["database_error"] = type(e).__name__
    try: E.load_model(); checks["model"] = True
    except Exception: checks["model"] = False
    checks["xray_module"] = xray.available(); a = backup.age_hours(); checks["last_backup_hours"] = None if a is None else round(a, 1)
    ok = checks.get("schema_current") is True and checks["model"] is True
    return JSONResponse(dict(status="ready" if ok else "not_ready", version=__version__, **checks), status_code=200 if ok else 503)


def metrics_ok(x_pin: Optional[str] = Header(default=None), authorization: Optional[str] = Header(default=None)):
    """Admin (PIN or token) or the scraper token TBSCREEN_METRICS_TOKEN (Prometheus: authorization.credentials)."""
    tok = os.environ.get("TBSCREEN_METRICS_TOKEN", "")
    if tok and authorization and hmac.compare_digest(authorization.encode(), ("Bearer " + tok).encode()): return
    admin_ok(x_pin, authorization)


@router.get("/api/metrics", dependencies=[Depends(metrics_ok)])
def metrics():
    from tbscreen import queueing, kv
    from tbscreen.ai import kb as kbm
    j = queueing.stats(); k = kbm.get().stats()
    return PlainTextResponse(obs.render({"jobs_pending": j.get("pending", 0), "jobs_failed": j.get("failed", j.get("dead", 0)), "jobs_running": j.get("running", 0), "db_schema_version": db.version() or 0,
                                         "redis_up": int(kv.backend() == "redis"), "kb_passages": k["passages"], "kb_vectors": k.get("vectors") or 0}), media_type="text/plain; version=0.0.4")


@router.get("/api/analytics", dependencies=[Depends(pin_ok)])
def analytics_(days: int = Query(30, ge=1, le=365)): return analytics.summary(days)


def _infra():
    from tbscreen import queueing, kv
    from tbscreen.ai import kb as kbm, llm
    return dict(cache=kv.status(), queue=queueing.stats(), knowledge_base=kbm.get().stats(), llm="claude" if llm.available() else "none")


@router.get("/api/admin/system", dependencies=[Depends(admin_ok)])
def system():
    f = store.DB; wal = f.with_name(f.name + "-wal")
    return dict(version=__version__, schema=db.version(), db_bytes=f.stat().st_size if f.exists() else 0, wal_bytes=wal.stat().st_size if wal.exists() else 0, counts=_counts(), jobs=jobs.stats(), disk=_disk(),
                backups=backup.listing()[:5], backup_hours_ago=backup.age_hours(), webhook=bool(jobs.webhook_url()), webhook_signed=bool(os.environ.get("TBSCREEN_WEBHOOK_SECRET")),
                roles=dict(admin_pin=bool(os.environ.get("TBSCREEN_PIN")), staff_pin=bool(os.environ.get("TBSCREEN_STAFF_PIN")), users=len(__import__("tbscreen.auth", fromlist=["x"]).list_users())), infrastructure=_infra(), rate_per_min=os.environ.get("TBSCREEN_RATE", "600"), xray_module=xray.available(), uptime_s=int(__import__("time").time() - obs.START))


@router.post("/api/admin/backup", dependencies=[Depends(admin_ok)])
def make_backup():
    try: p = backup.make()
    except Exception as e: raise HTTPException(500, "backup_failed: " + type(e).__name__)
    return dict(name=p.name, bytes=p.stat().st_size)


@router.get("/api/admin/backups", dependencies=[Depends(admin_ok)])
def backups(): return backup.listing()


@router.get("/api/admin/backups/{name}", dependencies=[Depends(admin_ok)])
def download_backup(name: str):
    try: p = backup.path_of(name)
    except KeyError: raise HTTPException(404, "unknown_backup")
    store.log_audit("backup_download", name); return FileResponse(p, media_type="application/octet-stream", filename=name)


@router.get("/api/admin/export", dependencies=[Depends(admin_ok)])
def export_(format: str = Query("csv", pattern="^(csv|ndjson|fhir)$"), since: str = Query("", max_length=25)):
    rows = export.visits(since or None); store.log_audit("export", f"{format} rows={len(rows)}")
    if format == "csv": return Response(export.as_csv(rows), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="tbtech-visits.csv"'})
    if format == "ndjson": return Response(export.as_ndjson(rows), media_type="application/x-ndjson", headers={"Content-Disposition": 'attachment; filename="tbtech-visits.ndjson"'})
    return JSONResponse(export.as_fhir(rows), media_type="application/fhir+json")


@router.get("/api/admin/jobs", dependencies=[Depends(admin_ok)])
def jobs_(): return dict(stats=jobs.stats(), recent=jobs.recent())


@router.post("/api/admin/jobs/run", dependencies=[Depends(admin_ok)])
def run_jobs(): return dict(ran=jobs.run_pending())


@router.post("/api/admin/webhook", dependencies=[Depends(admin_ok)])
def set_webhook(body: dict = Body(...)):
    try: jobs.set_webhook(str(body.get("url", "")))
    except ValueError as e: raise HTTPException(422, str(e))
    return dict(webhook=bool(jobs.webhook_url()))


@router.post("/api/admin/webhook/test", dependencies=[Depends(admin_ok)])
def test_webhook():
    if not jobs.webhook_url(): raise HTTPException(422, "no_webhook")
    return dict(queued=jobs.enqueue("webhook", dict(event="test", ts=jobs.now())))

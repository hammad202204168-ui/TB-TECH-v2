"""Assistant, knowledge base and background-job endpoints."""
import hashlib, os, re, secrets
from pathlib import Path
from typing import Optional
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from tbscreen import kv, obs, queueing, db, store
from tbscreen.ai import agent, kb as kbm, llm, paths
from api.screen import viewer_ok, pin_ok, admin_ok

router = APIRouter()
SID = re.compile(r"^[A-Za-z0-9_-]{16,48}$"); SESSION_TTL = 2 * 3600; MAX_TURNS = 12


class Chat(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(..., min_length=2, max_length=2000)
    session_id: Optional[str] = Field(None, pattern=SID.pattern)


class Search(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(..., min_length=2, max_length=500); k: int = Field(6, ge=1, le=10)


class Feedback(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: Optional[str] = Field(None, pattern=SID.pattern); rating: str = Field(..., pattern="^(up|down)$"); note: str = Field("", max_length=500)


def _patient_tools(): return os.environ.get("TBSCREEN_AI_PATIENT_TOOLS", "1") != "0"


@router.get("/api/assistant/status", dependencies=[Depends(viewer_ok)])
def status():
    return dict(llm="claude" if llm.available() else "none", model=os.environ.get("ANTHROPIC_MODEL", llm.DEFAULT_MODEL) if llm.available() else None, patient_tools=_patient_tools(), kb=kbm.get().stats(), cache=kv.status()["backend"],
                notice="Do not type names or phone numbers. Questions are sent to an outside AI service when a key is configured; obvious identifiers are removed first.")


@router.post("/api/assistant/chat", dependencies=[Depends(viewer_ok)])
def chat(b: Chat):
    sid = b.session_id or secrets.token_urlsafe(18); key = f"tb:sess:{sid}"; hist = kv.get_json(key) or []
    first = not hist; ck = None
    if first:                                                                   # identical first questions are answered from the cache (shared by all replicas through Redis)
        ck = "tb:ans:" + kv.digest(b.message.strip().lower(), os.environ.get("ANTHROPIC_MODEL", ""), llm.available(), kbm.get().stats()["passages"], _patient_tools()); hit = kv.get_json(ck)
        if hit: obs.count("cache", ns="answer", result="hit"); hit["cached"] = True; hit["session_id"] = sid; kv.set_json(key, [dict(role="user", content=b.message), dict(role="assistant", content=hit["answer"])], SESSION_TTL); return hit
        obs.count("cache", ns="answer", result="miss")
    r = agent.answer(b.message, hist, patient_tools=_patient_tools())
    hist = (hist + [dict(role="user", content=b.message if not r["redacted"] else agent.redact.redact(b.message)[0]), dict(role="assistant", content=r["answer"])])[-2 * MAX_TURNS:]; kv.set_json(key, hist, SESSION_TTL)
    r["session_id"] = sid; r["cached"] = False
    if ck and r["mode"] == "claude" and not r.get("degraded") and not any(t["tool"] == "screen_patient" for t in r["tools"]): kv.set_json(ck, {k: v for k, v in r.items() if k != "session_id"}, 3600)
    return r


@router.post("/api/assistant/search", dependencies=[Depends(viewer_ok)])
def search(b: Search):
    hits = kbm.get().search(b.query, b.k); return dict(query=b.query, results=[{k: h[k] for k in ("chunk_id", "doc_id", "title", "section", "text", "source", "licence", "score")} for h in hits])


@router.get("/api/assistant/sources/{doc_id}", dependencies=[Depends(viewer_ok)])
def source(doc_id: str):
    d = kbm.get().get_doc(doc_id)
    if not d: raise HTTPException(404, "not_found")
    return d


@router.post("/api/assistant/feedback", dependencies=[Depends(viewer_ok)])
def feedback(b: Feedback):
    with db.conn() as c: c.execute("INSERT INTO assistant_feedback(ts,session,rating,note) VALUES(?,?,?,?)", (queueing.jobs.now(), b.session_id, b.rating, b.note))
    return dict(ok=True)


def _save_upload(f: UploadFile, exts, limit):
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", Path(f.filename or "file").name)[-80:]
    if Path(name).suffix.lower() not in exts: raise HTTPException(415, "unsupported_type")
    raw = f.file.read(limit + 1)
    if len(raw) > limit: raise HTTPException(413, "file_too_large")
    d = paths.kb_dir() / "uploads"; d.mkdir(exist_ok=True); p = d / f"{secrets.token_hex(4)}-{name}"; p.write_bytes(raw); return p


@router.post("/api/assistant/kb/ingest", dependencies=[Depends(admin_ok)], status_code=202)
def kb_ingest(file: UploadFile = File(...)):
    p = _save_upload(file, (".md", ".txt", ".pdf"), 15 * 2**20); store.log_audit("kb_ingest", p.name); return dict(job_id=queueing.enqueue("kb_ingest", dict(path=str(p))))


@router.post("/api/assistant/kb/sync", dependencies=[Depends(admin_ok)], status_code=202)
def kb_sync(): return dict(job_id=queueing.enqueue("kb_sync", {}))


@router.post("/api/jobs/bulk-screen", dependencies=[Depends(pin_ok)], status_code=202)
def bulk(file: UploadFile = File(...)):
    p = _save_upload(file, (".csv",), 20 * 2**20); store.log_audit("bulk_screen", p.name); return dict(job_id=queueing.enqueue("bulk_screen", dict(path=str(p))))


@router.get("/api/jobs/{job_id}", dependencies=[Depends(pin_ok)])
def job(job_id: str):
    s = queueing.status(job_id)
    if not s: raise HTTPException(404, "not_found")
    return s


@router.get("/api/jobs/result/{name}", dependencies=[Depends(pin_ok)])
def job_file(name: str):
    if not re.fullmatch(r"[A-Za-z0-9._-]+\.scored\.csv", name): raise HTTPException(404, "not_found")
    p = paths.kb_dir() / "uploads" / name
    if not p.is_file(): raise HTTPException(404, "not_found")
    return FileResponse(p, media_type="text/csv", filename=name)

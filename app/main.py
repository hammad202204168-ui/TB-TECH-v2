"""One-command entrypoint (API + clinical web page):   python -m uvicorn app.main:app --port 8000
Open http://localhost:8000  (API docs: /docs)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.gzip import GZipMiddleware
from api.main import app
app.add_middleware(GZipMiddleware, minimum_size=700)

STATIC = Path(__file__).resolve().parent / "static"


@app.middleware("http")
async def headers(request, call_next):
    r = await call_next(request)
    r.headers.setdefault("X-Content-Type-Options", "nosniff"); r.headers.setdefault("X-Frame-Options", "DENY"); r.headers.setdefault("Referrer-Policy", "no-referrer")
    p = request.url.path
    r.headers.setdefault("Cache-Control", "public, max-age=300" if p.startswith(("/static/", "/assets/")) else "no-store")
    return r


@app.get("/", include_in_schema=False)
def home(): return FileResponse(STATIC / "index.html")


@app.get("/manifest.webmanifest", include_in_schema=False)
def manifest():
    from tbscreen.i18n import APP_NAME
    return JSONResponse(dict(name=APP_NAME, short_name=APP_NAME, start_url="/", display="standalone", background_color="#0B2540", theme_color="#0B2540", icons=[dict(src="/api/mascot/Lower?bg=0", sizes="any", type="image/svg+xml")]), media_type="application/manifest+json")


@app.get("/sw.js", include_in_schema=False)
def sw():
    # App shell only. Screening, records and reports always go to the server; nothing patient-related is cached.
    js = "const C='lens-shell-1',A=['/','/static/style.css'];self.addEventListener('install',e=>e.waitUntil(caches.open(C).then(c=>c.addAll(A)).then(()=>self.skipWaiting())));self.addEventListener('activate',e=>e.waitUntil(caches.keys().then(k=>Promise.all(k.filter(x=>x!==C).map(x=>caches.delete(x)))).then(()=>self.clients.claim())));self.addEventListener('fetch',e=>{const u=new URL(e.request.url);if(e.request.method!=='GET'||!A.includes(u.pathname))return;e.respondWith(fetch(e.request).then(r=>{const c=r.clone();caches.open(C).then(x=>x.put(e.request,c));return r}).catch(()=>caches.match(e.request)))});"
    return Response(js, media_type="application/javascript", headers={"Service-Worker-Allowed": "/"})


app.mount("/static", StaticFiles(directory=STATIC), name="static")
app.mount("/assets", StaticFiles(directory=Path(__file__).resolve().parent.parent / "assets"), name="assets")

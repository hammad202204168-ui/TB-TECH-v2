"""Background-job handlers for the knowledge base and bulk screening. Registered in jobs.HANDLERS, so they run on the SQLite worker thread or on Redis workers alike."""
import csv, io, json, re
from pathlib import Path
from . import jobs
from .ai import kb as _kb, paths


def kb_sync(_p):
    """Load shipped documents and embed missing passages."""
    return _kb.get().ensure_ready()


def kb_ingest(p):
    """Index one uploaded document saved in the knowledge folder (md/txt, or pdf if pdftotext exists)."""
    f = Path(p["path"]).resolve(); up = (paths.kb_dir() / "uploads").resolve()
    if up not in f.parents: raise ValueError("path outside the upload folder")
    if f.suffix.lower() == ".pdf":
        import subprocess
        t = subprocess.run(["pdftotext", "-layout", "-nopgbrk", str(f), "-"], capture_output=True, text=True, timeout=120).stdout
        if len(t) < 500: raise ValueError("no text in PDF (scanned?)")
        f = f.with_suffix(".txt"); f.write_text(t, encoding="utf-8")
    r = _kb.get().ingest_file(f); _kb.get().build_vectors(); return r


def bulk_screen(p):
    """Score a CSV of people (same columns as the batch template) in the background; writes <name>.scored.csv next to it."""
    import pandas as pd
    from . import engine as E
    src = Path(p["path"]).resolve(); up = (paths.kb_dir() / "uploads").resolve()
    if up not in src.parents: raise ValueError("path outside the upload folder")
    df = pd.read_csv(src); n = len(df)
    if n > 100_000: raise ValueError("too many rows (limit 100000)")
    out = E.score_table(df); dst = src.with_suffix(".scored.csv"); out.to_csv(dst, index=False)
    ok = int((out["row_status"].astype(str).str.startswith("ok")).sum())
    return dict(rows=n, scored=ok, skipped_or_error=n - ok, bands=out["band"].value_counts().to_dict(), file=dst.name)


jobs.HANDLERS.update(kb_sync=kb_sync, kb_ingest=kb_ingest, bulk_screen=bulk_screen)

"""Consistent database backups with SQLite's online backup API (safe while the app is running), integrity-checked and pruned.
Backups contain patient reference codes: keep the folder private. Restore: stop the app, copy a backup over data/screenings.db (delete the -wal/-shm files), start the app."""
import os, re, sqlite3, datetime as dt
from pathlib import Path
from . import db, store

NAME = re.compile(r"^tbtech-\d{8}-\d{6}\.db$")


def folder():
    p = Path(os.environ.get("TBSCREEN_BACKUP_DIR", "") or store.DB.parent / "backups"); p.mkdir(parents=True, exist_ok=True, mode=0o700); return p


def keep(): 
    try: return max(1, int(os.environ.get("BACKUP_KEEP", "14")))
    except ValueError: return 14


def make():
    d = folder(); dst = d / ("tbtech-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S") + ".db"); tmp = dst.with_suffix(".part")
    out = sqlite3.connect(tmp)
    try: db.conn().backup(out)
    finally: out.close()
    chk = sqlite3.connect(tmp)
    try: ok = chk.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally: chk.close()
    if not ok: tmp.unlink(missing_ok=True); raise RuntimeError("backup_failed_integrity")
    tmp.replace(dst)
    try: os.chmod(dst, 0o600)
    except OSError: pass
    prune(); store.log_audit("backup", dst.name); return dst


def listing():
    return [dict(name=p.name, bytes=p.stat().st_size, created=dt.datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="seconds")) for p in sorted(folder().glob("tbtech-*.db"), reverse=True) if NAME.match(p.name)]


def prune():
    for p in listing()[keep():]: (folder() / p["name"]).unlink(missing_ok=True)


def path_of(name):
    if not NAME.fullmatch(name or ""): raise KeyError(name)
    p = folder() / name
    if not p.is_file(): raise KeyError(name)
    return p


def age_hours():
    b = listing()
    return None if not b else (dt.datetime.now() - dt.datetime.fromisoformat(b[0]["created"])).total_seconds() / 3600

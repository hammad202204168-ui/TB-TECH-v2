"""Database layer: one reused connection per thread, safe PRAGMAs, and versioned schema migrations (table schema_migrations).
SQLite on purpose: one file, no server to run, WAL mode handles many readers and one writer, and the online backup API gives consistent copies.
Add a migration by appending to MIGRATIONS (never edit an applied one)."""
import sqlite3, threading, time, datetime as dt

_local = threading.local(); _lock = threading.Lock(); _done = set()

MIGRATIONS = [
    (1, "baseline", """
CREATE TABLE IF NOT EXISTS screenings(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, site TEXT, ref TEXT, tier TEXT, band TEXT, probability REAL, who_positive INTEGER, inputs TEXT, outcome TEXT);
CREATE TABLE IF NOT EXISTS visits(id INTEGER PRIMARY KEY AUTOINCREMENT, ref TEXT NOT NULL, ts TEXT NOT NULL, age REAL, male INTEGER, tb_history TEXT, symptoms TEXT, crp REAL, cad REAL, mode TEXT, tier TEXT,
  clinical_band TEXT, clinical_pos REAL, xray_band TEXT, xray_pos REAL, overall TEXT, position REAL, outcome TEXT, version TEXT);
CREATE INDEX IF NOT EXISTS visits_ref ON visits(ref, ts);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, action TEXT NOT NULL, detail TEXT);
CREATE TABLE IF NOT EXISTS shares(visit_id INTEGER PRIMARY KEY, token TEXT UNIQUE NOT NULL, phone TEXT, pdf BLOB, created TEXT NOT NULL, expires TEXT);
CREATE TABLE IF NOT EXISTS feedback(id INTEGER PRIMARY KEY AUTOINCREMENT, visit_id INTEGER NOT NULL, ts TEXT NOT NULL, kind TEXT NOT NULL, value TEXT NOT NULL);
"""),
    (2, "platform: prediction log, idempotency, job queue", """
CREATE TABLE IF NOT EXISTS predictions(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, version TEXT, mode TEXT, tier TEXT, band TEXT, overall TEXT, p REAL, position REAL, conformal TEXT,
  has_xray INTEGER NOT NULL DEFAULT 0, saved INTEGER NOT NULL DEFAULT 0, lang TEXT, latency_ms REAL);
CREATE INDEX IF NOT EXISTS predictions_ts ON predictions(ts);
CREATE TABLE IF NOT EXISTS idempotency(key TEXT NOT NULL, route TEXT NOT NULL, response TEXT NOT NULL, created TEXT NOT NULL, PRIMARY KEY(key, route));
CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, payload TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','running','done','failed')),
  attempts INTEGER NOT NULL DEFAULT 0, run_at TEXT NOT NULL, created TEXT NOT NULL, last_error TEXT);
CREATE INDEX IF NOT EXISTS jobs_due ON jobs(status, run_at);
"""),
    (3, "indexes for records, follow-ups and analytics", """
CREATE INDEX IF NOT EXISTS visits_ts ON visits(ts);
CREATE INDEX IF NOT EXISTS visits_outcome ON visits(outcome);
CREATE INDEX IF NOT EXISTS visits_overall ON visits(overall);
CREATE INDEX IF NOT EXISTS audit_ts ON audit(ts);
CREATE INDEX IF NOT EXISTS feedback_visit ON feedback(visit_id);
"""),
]
LATEST = MIGRATIONS[-1][0]


def _path():
    from . import store
    return str(store.DB)


def _open(path):
    from pathlib import Path
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(path, timeout=30); c.row_factory = sqlite3.Row
    for p in ("journal_mode=WAL", "synchronous=NORMAL", "busy_timeout=30000", "foreign_keys=ON", "temp_store=MEMORY", "cache_size=-16000", "wal_autocheckpoint=1000"): c.execute("PRAGMA " + p)
    return c


def migrate(c):
    """Each migration runs in one explicit transaction (Python's sqlite3 does not wrap DDL by itself), so it is applied completely or not at all.
    BEGIN IMMEDIATE takes the write lock, and the applied list is re-read inside it, so two processes starting together cannot apply the same migration twice."""
    c.execute("CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied TEXT NOT NULL)")
    if c.in_transaction: c.commit()
    for v, name, sql in MIGRATIONS:
        c.execute("BEGIN IMMEDIATE")
        try:
            if c.execute("SELECT 1 FROM schema_migrations WHERE version=?", (v,)).fetchone(): c.execute("ROLLBACK"); continue
            for stmt in [s.strip() for s in sql.split(";\n") if s.strip()]: c.execute(stmt)
            c.execute("INSERT INTO schema_migrations(version,name,applied) VALUES(?,?,?)", (v, name, dt.datetime.now().isoformat(timespec="seconds"))); c.execute("COMMIT")
        except BaseException:
            if c.in_transaction: c.execute("ROLLBACK")
            raise
    return c


def conn():
    """The calling thread's connection to the current database file (opened and migrated on first use)."""
    path = _path(); cs = getattr(_local, "conns", None)
    if cs is None: cs = _local.conns = {}
    c = cs.get(path)
    if c is None:
        c = cs[path] = _open(path)
    if path not in _done:
        with _lock:
            if path not in _done: migrate(c); _done.add(path)
    return c


def forget():
    """Drop this thread's cached connections and the migration memo (tests that switch database files; backups that replace the file)."""
    for c in getattr(_local, "conns", {}).values():
        try: c.close()
        except Exception: pass
    _local.conns = {}; _done.clear()


def version():
    try: return conn().execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
    except Exception: return None


def ping():
    t = time.perf_counter(); conn().execute("SELECT 1").fetchone(); return round((time.perf_counter() - t) * 1000, 2)

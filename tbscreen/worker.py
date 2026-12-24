"""Stand-alone worker:  python -m tbscreen.worker     (needs REDIS_URL to share a queue with the API; without Redis it works through the SQLite jobs table).
Run as many copies as you need. SIGTERM / Ctrl+C finish the current job and exit."""
import signal, threading, sys
from . import queueing, jobs, db, obs, __version__


def main():
    stop = threading.Event()
    for s in (signal.SIGINT, signal.SIGTERM): signal.signal(s, lambda *_: stop.set())
    db.conn(); obs.log("worker_start", version=__version__)
    from . import kb_jobs  # noqa: F401  registers the knowledge-base handlers
    queueing.run_forever(stop); obs.log("worker_stop"); return 0


if __name__ == "__main__": sys.exit(main())

import os
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent.parent


def kb_dir():
    from .. import store
    d = Path(os.environ.get("TBSCREEN_KB_DIR") or store.DB.parent / "kb"); d.mkdir(parents=True, exist_ok=True); return d


def docs_dir(): return Path(os.environ.get("TBSCREEN_KNOWLEDGE_DIR") or ROOT / "knowledge" / "docs")

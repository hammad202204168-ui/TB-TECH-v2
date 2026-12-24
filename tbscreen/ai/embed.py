"""Text -> vector. Two embedders:

* fastembed  BAAI/bge-small-en-v1.5 (384 dimensions, ONNX, runs on CPU, no GPU or PyTorch needed). Downloaded once to the knowledge-base folder.
* hash       signed hashing of words and word pairs into 512 dimensions. Needs nothing, works offline and in tests; weaker at synonyms.
TBSCREEN_EMBED=auto (default) | fastembed | hash.  TBSCREEN_EMBED_CACHE=folder for the downloaded model (the Docker image bakes it in).  The stored vectors remember which embedder made them; changing it re-embeds everything."""
import os, re, zlib, threading
import numpy as np
from . import paths
from .. import obs

_lock = threading.Lock(); _inst = None
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


def _norm(m):
    n = np.linalg.norm(m, axis=1, keepdims=True); n[n == 0] = 1; return (m / n).astype(np.float32)


class HashEmbedder:
    name, dim = "hash-512", 512
    _tok = re.compile(r"[a-z0-9]+")
    def embed(self, texts, query=False):
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, t in enumerate(texts):
            w = self._tok.findall(t.lower())
            for g in w + [a + "_" + b for a, b in zip(w, w[1:])]:
                h = zlib.crc32(g.encode()); out[i, h % self.dim] += 1.0 if (h >> 16) & 1 else -1.0
        return _norm(out)


class FastEmbedder:
    name, dim = "fastembed-bge-small-en-v1.5", 384
    def __init__(self):
        from fastembed import TextEmbedding
        self.m = TextEmbedding("BAAI/bge-small-en-v1.5", cache_dir=os.environ.get("TBSCREEN_EMBED_CACHE") or str(paths.kb_dir() / "models"))
    def embed(self, texts, query=False):
        if query: v = list(self.m.query_embed(texts))
        else: v = list(self.m.embed(texts, batch_size=32))
        return _norm(np.asarray(v, dtype=np.float32))


def get():
    global _inst
    with _lock:
        if _inst is not None: return _inst
        want = os.environ.get("TBSCREEN_EMBED", "auto").lower()
        if want in ("auto", "fastembed"):
            try: _inst = FastEmbedder(); _inst.embed(["warm up"]); return _inst
            except Exception as e:
                if want == "fastembed": raise
                obs.log("embedder_fallback", error=type(e).__name__, to="hash")
        _inst = HashEmbedder(); return _inst


def reset(): 
    global _inst
    with _lock: _inst = None

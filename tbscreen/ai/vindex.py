"""Vector index (the "vector database"). One interface, two engines:

* QdrantIndex  Qdrant: embedded (a folder, no server) or a server when QDRANT_URL is set (docker-compose and Kubernetes start one).
               The embedded mode allows ONE process at a time; use the server for several API replicas or workers.
* NumpyIndex   exact cosine search in memory, saved to a .npz file. No dependency, fine up to ~100k passages.
TBSCREEN_VECTOR=auto (default: qdrant if the library is installed) | qdrant | numpy."""
import os, threading
import numpy as np
from . import paths
from .. import obs

COLLECTION = "tb_kb"


class NumpyIndex:
    name = "numpy"
    def __init__(self, dim, path=None):
        self.dim = dim; self.path = path or paths.kb_dir() / "vectors.npz"; self.lock = threading.Lock(); self.ids = np.zeros(0, dtype=np.int64); self.docs = np.zeros(0, dtype=object); self.m = np.zeros((0, dim), dtype=np.float32)
        if self.path.exists():
            try:
                z = np.load(self.path, allow_pickle=True)
                if z["m"].shape[1] == dim: self.ids, self.docs, self.m = z["ids"], z["docs"], z["m"]
            except Exception: pass
    def _save(self):
        tmp = self.path.with_suffix(".tmp.npz"); np.savez(tmp, ids=self.ids, docs=self.docs, m=self.m); os.replace(tmp, self.path)
    def upsert(self, ids, vecs, doc_ids):
        with self.lock:
            keep = ~np.isin(self.ids, ids); self.ids = np.concatenate([self.ids[keep], np.asarray(ids, dtype=np.int64)]); self.docs = np.concatenate([self.docs[keep], np.asarray(doc_ids, dtype=object)]); self.m = np.vstack([self.m[keep], vecs]); self._save()
    def delete_doc(self, doc_id):
        with self.lock:
            keep = self.docs != doc_id; self.ids, self.docs, self.m = self.ids[keep], self.docs[keep], self.m[keep]; self._save()
    def search(self, vec, k):
        with self.lock:
            if not len(self.ids): return []
            s = self.m @ vec; top = np.argsort(-s)[:k]; return [(int(self.ids[i]), float(s[i])) for i in top]
    def count(self): return int(len(self.ids))
    def clear(self):
        with self.lock: self.ids = np.zeros(0, dtype=np.int64); self.docs = np.zeros(0, dtype=object); self.m = np.zeros((0, self.dim), dtype=np.float32); self._save()


class QdrantIndex:
    name = "qdrant"
    def __init__(self, dim):
        from qdrant_client import QdrantClient, models
        self.models = models; self.dim = dim; url = os.environ.get("QDRANT_URL", "").strip()
        self.c = QdrantClient(url=url, api_key=os.environ.get("QDRANT_API_KEY") or None, timeout=20) if url else QdrantClient(path=str(paths.kb_dir() / "qdrant"))
        self.mode = "server" if url else "embedded"
        try: ok = self.c.collection_exists(COLLECTION)
        except AttributeError: ok = COLLECTION in [x.name for x in self.c.get_collections().collections]
        if ok:
            size = self.c.get_collection(COLLECTION).config.params.vectors.size
            if size != dim: self.c.delete_collection(COLLECTION); ok = False
        if not ok: self.c.create_collection(COLLECTION, vectors_config=models.VectorParams(size=dim, distance=models.Distance.COSINE))
    def upsert(self, ids, vecs, doc_ids):
        pts = [self.models.PointStruct(id=int(i), vector=v.tolist(), payload={"doc_id": d}) for i, v, d in zip(ids, vecs, doc_ids)]
        for i in range(0, len(pts), 128): self.c.upsert(COLLECTION, points=pts[i:i + 128], wait=True)
    def delete_doc(self, doc_id):
        self.c.delete(COLLECTION, points_selector=self.models.FilterSelector(filter=self.models.Filter(must=[self.models.FieldCondition(key="doc_id", match=self.models.MatchValue(value=doc_id))])), wait=True)
    def search(self, vec, k):
        r = self.c.query_points(COLLECTION, query=vec.tolist(), limit=k, with_payload=False).points
        return [(int(p.id), float(p.score)) for p in r]
    def count(self): return int(self.c.count(COLLECTION, exact=True).count)
    def clear(self):
        self.c.delete_collection(COLLECTION); self.c.create_collection(COLLECTION, vectors_config=self.models.VectorParams(size=self.dim, distance=self.models.Distance.COSINE))


def make(dim):
    want = os.environ.get("TBSCREEN_VECTOR", "auto").lower()
    if want in ("auto", "qdrant"):
        try: return QdrantIndex(dim)
        except Exception as e:
            if want == "qdrant": raise
            obs.log("vector_fallback", error=type(e).__name__, to="numpy")
    return NumpyIndex(dim)

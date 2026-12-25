"""Knowledge base: documents -> passages (SQLite, the source of truth) -> vectors (Qdrant or numpy) + keyword index (BM25).
Search is hybrid: dense (meaning) and BM25 (exact terms such as 'rifampicin' or 'CAD4TB') are fused with reciprocal-rank fusion, at most 2 passages per document."""
import math, re, threading, time, datetime as dt
from pathlib import Path
import numpy as np
from . import chunking, embed, vindex, paths
from .. import db, kv, obs

STOP = set("a an and are as at be but by for from has have in into is it its of on or that the their there these this to was were which with not can may also than then they been being such when who how what where does do did if we our us more most other any all some".split())
_tok = re.compile(r"[a-z0-9][a-z0-9\-]*")
K1, B, RRF = 1.5, 0.75, 60
DOC_COVER_MIN = 0.45   # share (by rarity) of the non-topic words of a question that one document must contain
PASSAGE_COVER_MIN = 0.5   # share (by rarity) of the non-topic question words that ONE passage must contain; documents are whole papers now, so the document test alone is too easy
UNKNOWN_MAX = 0.5   # share of the question made of words found nowhere in the knowledge base; set from the dev split of knowledge/eval_oos.jsonl


def tokens(s):
    out = []
    for w in _tok.findall(s.lower()):
        if w in STOP or len(w) < 2: continue
        if len(w) > 4 and w.endswith("s") and not w.endswith("ss"): w = w[:-1]
        out.append(w)
    return out


class KnowledgeBase:
    def __init__(self):
        self.lock = threading.RLock(); self._idx = None; self._emb = None; self._bm = None; self._bm_ver = None

    # ---- engines (opened lazily so importing the app stays cheap) ----------------------------------------------------------
    def emb(self):
        if self._emb is None: self._emb = embed.get()
        return self._emb

    def index(self):
        with self.lock:
            if self._idx is None:
                self._idx = vindex.make(self.emb().dim); self._check_embedder()
            return self._idx

    def _check_embedder(self):
        """Vectors made by another embedder cannot be compared with new ones: start over."""
        import json
        c = db.conn(); r = c.execute("SELECT value FROM internal_kv WHERE key='kb_embedder'").fetchone(); cur = self.emb().name; r = (json.loads(r[0]),) if r else None
        if r and r[0] != cur or (not r and self._idx.count() and c.execute("SELECT COUNT(*) FROM kb_chunks WHERE embedded=1").fetchone()[0] == 0):
            self._idx.clear()
            with c: c.execute("UPDATE kb_chunks SET embedded=0")
        with c: c.execute("INSERT INTO internal_kv(key,value) VALUES('kb_embedder',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (json.dumps(cur),))

    # ---- ingest ------------------------------------------------------------------------------------------------------------
    def ingest_text(self, doc_id, title, body, meta=None):
        """Add or replace one document (skipped when the text is unchanged). Passages are searchable by keyword at once; vectors come from build_vectors()."""
        meta = meta or {}; digest = chunking.sha(title + "\n" + body); c = db.conn()
        r = c.execute("SELECT sha FROM kb_docs WHERE id=?", (doc_id,)).fetchone()
        if r and r[0] == digest: return dict(id=doc_id, status="unchanged")
        parts = chunking.chunk(body, title)
        if not parts: raise ValueError("no usable text in document")
        with self.lock:
            if r: self.index().delete_doc(doc_id)
            with c:
                c.execute("DELETE FROM kb_docs WHERE id=?", (doc_id,))
                c.execute("INSERT INTO kb_docs(id,title,source,kind,licence,year,sha,chunks,added) VALUES(?,?,?,?,?,?,?,?,?)", (doc_id, title[:300], meta.get("source", ""), meta.get("kind", "document"), meta.get("licence", ""), str(meta.get("year", "") or ""), digest, len(parts), dt.datetime.now().isoformat(timespec="seconds")))
                c.executemany("INSERT INTO kb_chunks(doc_id,ord,section,text) VALUES(?,?,?,?)", [(doc_id, i, s, t) for i, (s, t) in enumerate(parts)])
        obs.count("kb_ingest", result="replaced" if r else "added"); return dict(id=doc_id, status="replaced" if r else "added", chunks=len(parts))

    def ingest_file(self, path):
        p = Path(path); raw = p.read_text(encoding="utf-8", errors="replace"); meta, body = chunking.parse_front(raw)
        return self.ingest_text(meta.get("id") or re.sub(r"[^A-Za-z0-9._-]+", "-", p.stem)[:80], meta.get("title") or p.stem, body, meta)

    def sync_dir(self, d=None):
        """Ingest every .md/.txt under the knowledge folder. Returns counts. Documents are never deleted here."""
        d = Path(d or paths.docs_dir()); res = dict(added=0, replaced=0, unchanged=0, failed=[])
        for f in sorted(list(d.glob("*.md")) + list(d.glob("*.txt"))):
            try: res[self.ingest_file(f)["status"]] += 1
            except Exception as e: res["failed"].append(f"{f.name}: {e}")
        return res

    def remove(self, doc_id):
        with self.lock:
            self.index().delete_doc(doc_id)
            with db.conn() as c: return c.execute("DELETE FROM kb_docs WHERE id=?", (doc_id,)).rowcount

    def build_vectors(self, batch=48, limit=None):
        """Embed passages that have no vector yet. Returns how many were embedded."""
        c = db.conn(); n = 0; idx = self.index()
        while True:
            rows = c.execute("SELECT id, doc_id, section, text FROM kb_chunks WHERE embedded=0 ORDER BY id LIMIT ?", (batch,)).fetchall()
            if not rows or (limit and n >= limit): break
            v = self.emb().embed([f"{r['section']}. {r['text']}" if r["section"] else r["text"] for r in rows])
            idx.upsert([r["id"] for r in rows], v, [r["doc_id"] for r in rows])
            with c: c.executemany("UPDATE kb_chunks SET embedded=1 WHERE id=?", [(r["id"],) for r in rows])
            n += len(rows)
        return n

    # ---- search ------------------------------------------------------------------------------------------------------------
    def _bm25(self):
        c = db.conn(); ver = tuple(c.execute("SELECT COUNT(*), COALESCE(MAX(id),0) FROM kb_chunks").fetchone())
        with self.lock:
            if self._bm_ver == ver and self._bm is not None: return self._bm
            post, dl, ids, docs = {}, [], [], []
            for r in c.execute("SELECT id, doc_id, section, text FROM kb_chunks ORDER BY id"):
                tk = tokens((r["section"] or "") + " " + r["text"]); ids.append(r["id"]); docs.append(r["doc_id"]); dl.append(len(tk))
                tf = {}
                for t in tk: tf[t] = tf.get(t, 0) + 1
                for t, f in tf.items(): post.setdefault(t, []).append((len(ids) - 1, f))
            self._bm = dict(post=post, dl=np.array(dl or [1], dtype=np.float32), ids=ids, docs=docs, avg=float(np.mean(dl)) if dl else 1.0); self._bm_ver = ver; return self._bm

    def bm25(self, query, k=30):
        bm = self._bm25(); n = len(bm["ids"]); sc = {}
        for t in set(tokens(query)):
            pl = bm["post"].get(t)
            if not pl: continue
            idf = math.log(1 + (n - len(pl) + 0.5) / (len(pl) + 0.5))
            for i, f in pl: sc[i] = sc.get(i, 0.0) + idf * f * (K1 + 1) / (f + K1 * (1 - B + B * bm["dl"][i] / bm["avg"]))
        return [(bm["ids"][i], s) for i, s in sorted(sc.items(), key=lambda x: -x[1])[:k]]

    # ---- is the question covered at all? -------------------------------------------------------------------------------
    ASK = set("what how who which when where why does do did use used using i my me you your should would could will about between after before during get got make need give tell explain best good way ways recommended recommend say says said show shows showed learn learned found find finds project achieve overview ka ke ki ko se mein me hai hain hy kya kitni kitna kitne liye aur ya par ho hota hoti kaise kyun kab kahan".split())  # + common Roman-Urdu function words

    def topic_terms(self):
        """-> (strong, weak, off_topic) tuples read from knowledge/topic_terms.txt"""
        if getattr(self, "_topic", None) is None:
            f = Path(__file__).resolve().parent.parent.parent / "knowledge" / "topic_terms.txt"; sec = {"strong": [], "weak": [], "off_topic": []}; cur = None
            for l in (f.read_text(encoding="utf-8").splitlines() if f.exists() else []):
                l = l.strip().lower()
                if not l or l.startswith("#"): continue
                if l in ("[strong]", "[weak]", "[off_topic]"): cur = l[1:-1]
                elif cur: sec[cur].append(l)
            self._topic = (tuple(sec["strong"]), tuple(sec["weak"]), tuple(sec["off_topic"]))
        return self._topic

    def support(self, query):
        """Is this question about what the knowledge base contains? Search always returns the nearest passages, even for 'who won the cricket world cup?'.
        Two keyword checks, independent of the embedder:
          topic      - does the question use one strong or two weak words from knowledge/topic_terms.txt (tuberculosis, sputum, radiograph; screening + symptoms ...)?
          unknown    - how much of the question (weighted by rarity) is made of words that appear nowhere in the knowledge base?
        -> dict(supported, topic [matched words], unknown [words], unknown_share 0..1)."""
        pcov = 1.0
        q = " " + re.sub(r"[^\w\-]+", " ", (query or "").lower()) + " "
        strong, weak, off = self.topic_terms(); words = q.replace("-", " ").split()  # 'post-TB' counts as 'post' and 'TB'
        blocked = sorted({w for w in words for e in off if (w == e[:-1] if e.endswith("=") else w.startswith(e))})
        def hits(terms):  # distinct question words (or phrases) that match, so 'screen' and 'screening' do not count twice for the word 'screening'
            found = {w for w in words if any(w.startswith(t) for t in terms if " " not in t)}
            return sorted(found | {t for t in terms if " " in t and (" " + t) in q})
        st, wk = hits(strong), hits(weak); topic = st + wk; on_topic = bool(st) or len(wk) >= 2 or not (strong or weak)   # no word list found: the gate is off, never 'refuse everything'
        bm = self._bm25(); n = len(bm["ids"]); terms = [t for t in dict.fromkeys(tokens(query)) if t not in self.ASK]
        w, unknown = {}, []
        for t in terms:
            pl = bm["post"].get(t)
            if pl: w[t] = math.log(1 + (n - len(pl) + 0.5) / (len(pl) + 0.5))
            else: w[t] = math.log(1 + n); unknown.append(t)
        tot = sum(w.values()) or 1.0; share = sum(w[t] for t in unknown) / tot
        # the rest of the question (words that are not topic words) should be found together in ONE document; 'website', 'stock price' and 'market size' are
        # not, however many TB words surround them
        rest = [t for t in terms if not any(t.startswith(x) for x in strong + weak if " " not in x)]; cov = 1.0
        if rest:
            wr = {t: w[t] for t in rest}; per = {}
            for t in rest:
                for i in {bm["docs"][j] for j, _f in bm["post"].get(t, ())}: per[i] = per.get(i, 0.0) + wr[t]
            cov = (max(per.values()) if per else 0.0) / sum(wr.values())
            pp = {}
            for t in rest:
                for j, _f in bm["post"].get(t, ()): pp[j] = pp.get(j, 0.0) + wr[t]
            pcov = (max(pp.values()) if pp else 0.0) / sum(wr.values())
        return dict(supported=on_topic and not blocked and share <= UNKNOWN_MAX and cov >= DOC_COVER_MIN and pcov >= PASSAGE_COVER_MIN, on_topic=on_topic, off_topic=blocked, topic=topic, unknown=unknown, unknown_share=round(share, 3), doc_cover=round(cov, 3), passage_cover=round(pcov, 3))

    def dense(self, query, k=30):
        idx = self.index()
        if not idx.count(): return []
        return idx.search(self.emb().embed([query], query=True)[0], k)

    def search(self, query, k=6, mode="hybrid", per_doc=2, use_cache=True):
        """-> list of dict(chunk_id, doc_id, title, section, text, source, licence, kind, score). mode: hybrid | dense | bm25."""
        query = (query or "").strip()[:500]
        if not query: return []
        ver = tuple(db.conn().execute("SELECT COUNT(*), COALESCE(MAX(id),0) FROM kb_chunks").fetchone())
        def run():
            lists = []
            if mode in ("hybrid", "bm25"): lists.append(self.bm25(query))
            if mode in ("hybrid", "dense"):
                try: lists.append(self.dense(query))
                except Exception as e: obs.log("kb_dense_failed", error=type(e).__name__)
            fused = {}
            for L in lists:
                for rank, (cid, _) in enumerate(L): fused[cid] = fused.get(cid, 0.0) + 1.0 / (RRF + rank + 1)
            order = [cid for cid, _ in sorted(fused.items(), key=lambda x: -x[1])]
            rows = self._fetch(order[: k * 4]); out, seen = [], {}
            for cid in order:
                r = rows.get(cid)
                if not r or seen.get(r["doc_id"], 0) >= per_doc: continue
                seen[r["doc_id"]] = seen.get(r["doc_id"], 0) + 1; out.append(dict(chunk_id=cid, doc_id=r["doc_id"], title=r["title"], section=r["section"] or "", text=r["text"], source=r["source"], licence=r["licence"], kind=r["kind"], score=round(fused[cid], 5)))
                if len(out) >= k: break
            return out
        return kv.cached("kb", 300, run, query.lower(), k, mode, per_doc, ver, self.emb().name) if use_cache else run()

    def _fetch(self, ids):
        if not ids: return {}
        q = ",".join("?" * len(ids))
        return {r["id"]: r for r in db.conn().execute(f"SELECT c.id, c.doc_id, c.section, c.text, d.title, d.source, d.licence, d.kind FROM kb_chunks c JOIN kb_docs d ON d.id=c.doc_id WHERE c.id IN ({q})", ids)}

    def get_doc(self, doc_id):
        r = db.conn().execute("SELECT id,title,source,kind,licence,year,chunks,added FROM kb_docs WHERE id=?", (doc_id,)).fetchone(); return dict(r) if r else None

    def stats(self):
        c = db.conn(); d = c.execute("SELECT COUNT(*), COALESCE(SUM(chunks),0) FROM kb_docs").fetchone(); e = c.execute("SELECT COUNT(*) FROM kb_chunks WHERE embedded=1").fetchone()[0]
        out = dict(documents=d[0], passages=d[1], embedded=e, ready=bool(d[1]) and e == d[1])
        try: out.update(embedder=self.emb().name, vector_index=self.index().name, vectors=self.index().count())
        except Exception as ex: out.update(embedder=None, vector_index=None, error=type(ex).__name__)
        return out

    def ensure_ready(self):
        """Start-up helper: load the shipped documents and embed what is missing. Safe to call repeatedly."""
        r = self.sync_dir(); r["embedded"] = self.build_vectors(); return r


_kb = None; _kb_lock = threading.Lock()


def get():
    global _kb
    with _kb_lock:
        if _kb is None: _kb = KnowledgeBase()
        return _kb


def reset_for_tests():
    global _kb
    _kb = None; embed.reset()

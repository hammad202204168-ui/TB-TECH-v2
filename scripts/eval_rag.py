"""Measure retrieval quality on knowledge/eval.jsonl (30 questions written from the documents' own abstracts; each lists the document(s) that answer it).

    python scripts/eval_rag.py                       # uses the configured embedder / vector index (TBSCREEN_EMBED, TBSCREEN_VECTOR)
    python scripts/eval_rag.py --md docs/RAG_EVAL.md # also write a report

Reports hit@1, hit@3, hit@5 and MRR for keyword-only (BM25), meaning-only (dense) and hybrid search. A hit means a returned passage belongs to an expected document."""
import argparse, json, os, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--md"); ap.add_argument("--workdir"); a = ap.parse_args()
    work = a.workdir or tempfile.mkdtemp(prefix="tb_eval_"); os.environ.setdefault("TBSCREEN_DB", f"{work}/eval.db"); os.environ.setdefault("TBSCREEN_KB_DIR", f"{work}/kb")
    from tbscreen.ai import kb as K
    k = K.get(); t = time.time(); r = k.ensure_ready(); st = k.stats(); print(f"indexed {st['documents']} documents / {st['passages']} passages with {st['embedder']} + {st['vector_index']} in {time.time() - t:.0f}s", flush=True)
    qs = [json.loads(x) for x in (ROOT / "knowledge" / "eval.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]; res = {}
    for mode in ("bm25", "dense", "hybrid"):
        h1 = h3 = h5 = 0; rr = 0.0; miss = []
        for q in qs:
            docs = [h["doc_id"] for h in k.search(q["q"], 5, mode=mode, per_doc=5, use_cache=False)]; rank = next((i + 1 for i, d in enumerate(docs) if d in q["expect"]), None)
            if rank: h5 += 1; h3 += rank <= 3; h1 += rank == 1; rr += 1 / rank
            else: miss.append(q["q"])
        n = len(qs); res[mode] = dict(hit1=h1 / n, hit3=h3 / n, hit5=h5 / n, mrr=rr / n, misses=miss)
    print(f"\n{'mode':8} {'hit@1':>6} {'hit@3':>6} {'hit@5':>6} {'MRR':>6}")
    for m, v in res.items(): print(f"{m:8} {v['hit1']:6.2f} {v['hit3']:6.2f} {v['hit5']:6.2f} {v['mrr']:6.2f}")
    if a.md:
        L = [f"# Retrieval evaluation", "", f"{len(qs)} questions written from the abstracts of the shipped documents ({st['documents']} documents, {st['passages']} passages). Embedder: `{st['embedder']}`; vector index: `{st['vector_index']}`.", "",
             "| search | hit@1 | hit@3 | hit@5 | MRR |", "|---|---|---|---|---|"] + [f"| {m} | {v['hit1']:.2f} | {v['hit3']:.2f} | {v['hit5']:.2f} | {v['mrr']:.2f} |" for m, v in res.items()]
        L += ["", "A hit means one of the top passages comes from a document that answers the question. Questions were written from the same abstracts the documents contain, so this measures whether search finds the right document, not whether the final answer is correct.", ""]
        for m, v in res.items():
            if v["misses"]: L += [f"**Missed by {m} (top 5):**"] + [f"- {x}" for x in v["misses"]] + [""]
        Path(a.md).write_text("\n".join(L), encoding="utf-8")
    return 0


if __name__ == "__main__": sys.exit(main())

"""Builds a supervised fine-tuning set (chat JSONL) that teaches an open model the *format* of this app's assistant:
answer only from numbered sources, cite them as [S1], say so when the sources do not cover the question.

Each example = a question + 3 retrieved passages (one is the right one, two are distractors) -> an answer made of the right passage's own sentences with its [S#] label.
It teaches grounding and citation habit. It does NOT add medical knowledge, and the answers are extractive, not written by an expert.
Questions come from (a) knowledge/eval.jsonl, (b) section headings of the shipped documents.      python scripts/build_sft_data.py --out data/sft
Held-out split is by DOCUMENT, so the test set never shares a source with training."""
import argparse, json, random, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tbscreen.ai import chunking, paths
from tbscreen.ai.agent import _lead

SYSTEM = ("You answer TB questions using only the numbered sources. Cite every claim as [S1], [S2]. "
          "If the sources do not answer the question, say so. Screening support, not a diagnosis; do not give a diagnosis or a dose.")
NO_ANSWER = "The sources I was given do not answer this question. Please ask a clinician or check the national TB guideline."


def passages():
    out = []
    for f in sorted(Path(paths.docs_dir()).glob("*.md")):
        meta, body = chunking.parse_front(f.read_text(encoding="utf-8"))
        for section, text in chunking.chunk(body, meta.get("title", "")):
            if 200 <= len(text) <= 1500 and section: out.append(dict(doc=f.stem, section=section, text=text.strip()))
    return out


def question(sec):
    s = re.sub(r"^[\d.\s]+", "", sec).strip(" :.").lower()
    return f"What do the sources say about {s}?" if len(s) > 3 else None


def build(seed=0, per_doc=12):
    r = random.Random(seed); P = passages(); by_doc = {}
    for p in P: by_doc.setdefault(p["doc"], []).append(p)
    docs = sorted(by_doc); r.shuffle(docs); test_docs = set(docs[: max(3, len(docs) // 8)]); train, test = [], []
    for d in docs:
        cand = [p for p in by_doc[d] if question(p["section"])]; r.shuffle(cand)
        for p in cand[:per_doc]:
            others = [q for q in P if q["doc"] != d]; ctx = [p] + r.sample(others, 2); r.shuffle(ctx); lab = {id(q): f"S{i + 1}" for i, q in enumerate(ctx)}
            src = "\n\n".join(f"[{lab[id(q)]}] {q['text'][:900]}" for q in ctx); ans = f"{_lead(p['text'])} [{lab[id(p)]}]"
            (test if d in test_docs else train).append(dict(messages=[dict(role="system", content=SYSTEM), dict(role="user", content=f"Sources:\n{src}\n\nQuestion: {question(p['section'])}"), dict(role="assistant", content=ans)], doc=d))
        # unanswerable: the question's passage is NOT in the context -> the model must say the sources do not cover it
        for p in cand[per_doc: per_doc + 3]:
            ctx = r.sample([q for q in P if q["doc"] != d], 3); src = "\n\n".join(f"[S{i + 1}] {q['text'][:900]}" for i, q in enumerate(ctx))
            (test if d in test_docs else train).append(dict(messages=[dict(role="system", content=SYSTEM), dict(role="user", content=f"Sources:\n{src}\n\nQuestion: {question(p['section'])}"), dict(role="assistant", content=NO_ANSWER)], doc=d))
    r.shuffle(train); return train, test


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default=str(ROOT / "data" / "sft")); ap.add_argument("--per-doc", type=int, default=12); a = ap.parse_args()
    tr, te = build(per_doc=a.per_doc); out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    for name, rows in (("train", tr), ("test", te)):
        with open(out / f"{name}.jsonl", "w", encoding="utf-8") as f:
            for x in rows: f.write(json.dumps(dict(messages=x["messages"]), ensure_ascii=False) + "\n")
    print(f"train {len(tr)}  test {len(te)}  (split by document)  -> {out}")


if __name__ == "__main__": main()

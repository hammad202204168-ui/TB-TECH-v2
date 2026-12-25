"""Does a TB question get an answer-bearing citation?  Scores knowledge/eval_tb_unseen.jsonl against the knowledge base.

    python scripts/eval_citations.py [--split A] [--md docs/CITATION_EVAL.md] [--misses]

For each question the file lists two regular expressions ('evidence'): a passage only counts as answer-bearing when it matches BOTH.
Reported per question set: gate passes (not wrongly refused), evidence in the top 5 passages (hit@5), in the top 1 (hit@1).
This measures whether the right text is cited; it does not grade a written answer (that needs a model and a person)."""
import argparse, json, os, re, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))


WINDOW = 300


def answer_bearing(evidence, text):
    """All evidence patterns must occur together inside one window of WINDOW characters: a passing mention elsewhere in a long passage does not count."""
    t = re.sub(r"\s+", " ", text)
    for i in range(0, max(1, len(t) - WINDOW // 2), WINDOW // 2):
        w = t[i:i + WINDOW]
        if all(re.search(e, w, re.I) for e in evidence): return True
    return False


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--split"); ap.add_argument("--misses", action="store_true"); ap.add_argument("--mode", default="hybrid"); a = ap.parse_args(); work = tempfile.mkdtemp(prefix="cit_")
    os.environ.setdefault("TBSCREEN_DB", f"{work}/a.db"); os.environ.setdefault("TBSCREEN_KB_DIR", f"{work}/kb"); os.environ.setdefault("TBSCREEN_VECTOR", "numpy")
    from tbscreen.ai import kb as K
    k = K.get(); k.ensure_ready(); st = k.stats(); print(f"{st['documents']} documents, {st['passages']} passages, embedder {st['embedder']}")
    rows = [json.loads(x) for x in (ROOT / "knowledge" / "eval_tb_unseen.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    if a.split: rows = [r for r in rows if r["split"] == a.split]
    out = {}; miss = []
    for r in rows:
        g = k.support(r["q"])["supported"]; hits = k.search(r["q"], 5, mode=a.mode, per_doc=2, use_cache=False)
        ok = [answer_bearing(r["evidence"], h["text"]) for h in hits]
        s = out.setdefault(r["split"], dict(n=0, gate=0, h5=0, h1=0, both=0)); s["n"] += 1; s["gate"] += g; s["h5"] += any(ok); s["h1"] += bool(ok and ok[0]); s["both"] += g and any(ok)
        if not (g and any(ok)): miss.append((r["split"], "gate-refused" if not g else "no evidence", r["q"]))
    print(f"\n{'set':5} {'n':>4} {'not refused':>12} {'evidence@5':>11} {'evidence@1':>11} {'cited & answered':>17}")
    for sp, s in sorted(out.items()): n = s["n"]; print(f"{sp:5} {n:4d} {s['gate'] / n:12.0%} {s['h5'] / n:11.0%} {s['h1'] / n:11.0%} {s['both'] / n:17.0%}")
    if a.misses: print("\nmisses:"); [print(" ", *m) for m in miss]


main()

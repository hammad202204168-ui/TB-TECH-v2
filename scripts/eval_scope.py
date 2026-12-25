"""Does the assistant know what it does NOT know?  Scores the scope gate (KnowledgeBase.support) on knowledge/eval_oos.jsonl.

    python scripts/eval_scope.py                     # both splits
    python scripts/eval_scope.py --md docs/SCOPE_EVAL.md

Rows: q, expect (documents that answer it; empty = the knowledge base cannot answer), split (dev = used to set the gate, test = written after the gate was frozen), category.
Out-of-scope questions should be REFUSED, in-scope questions should be KEPT. The gate is pure keyword statistics, so the embedder does not matter."""
import argparse, json, os, sys, tempfile
from collections import defaultdict
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--md"); a = ap.parse_args(); work = tempfile.mkdtemp(prefix="scope_")
    os.environ.update(TBSCREEN_DB=f"{work}/a.db", TBSCREEN_KB_DIR=f"{work}/kb", TBSCREEN_EMBED="hash", TBSCREEN_VECTOR="numpy")
    from tbscreen.ai import kb as K
    k = K.get(); k.sync_dir(); rows = [json.loads(x) for x in (ROOT / "knowledge" / "eval_oos.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    res = defaultdict(lambda: [0, 0]); wrong = defaultdict(list)
    for r in rows:
        s = k.support(r["q"]); in_scope = bool(r["expect"]); ok = s["supported"] == in_scope; key = (r["split"], r["category"]); res[key][0] += ok; res[key][1] += 1
        if not ok: wrong[r["split"]].append((r["category"], "kept" if s["supported"] else "refused", r["q"]))
    out = ["| split | category | correct | of | rate |", "|---|---|---|---|---|"]
    for (sp, cat), (g, n) in sorted(res.items()): out.append(f"| {sp} | {cat} | {g} | {n} | {g / n:.0%} |")
    for sp in sorted({r["split"] for r in rows}):
        oos = [v for (s, c), v in res.items() if s == sp and c in ("unrelated", "other_medicine", "tb_adjacent")]; ins = [v for (s, c), v in res.items() if s == sp and c == "in_scope"]
        if oos and ins: out.append(f"| **{sp}** | **out-of-scope refused** | {sum(v[0] for v in oos)} | {sum(v[1] for v in oos)} | {sum(v[0] for v in oos) / sum(v[1] for v in oos):.0%} |"); out.append(f"| **{sp}** | **in-scope kept** | {sum(v[0] for v in ins)} | {sum(v[1] for v in ins)} | {sum(v[0] for v in ins) / sum(v[1] for v in ins):.0%} |")
    txt = "\n".join(out); print(txt)
    for sp in sorted({r["split"] for r in rows}):
        print(f"\nwrong on {sp}:"); [print("  ", c, w, q) for c, w, q in wrong[sp]]
    if a.md: Path(a.md).write_text("RESULTS\n\n" + txt + "\n", encoding="utf-8")


main()

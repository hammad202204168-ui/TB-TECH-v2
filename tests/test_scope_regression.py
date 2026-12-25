"""The out-of-scope results in docs/SCOPE_EVAL.md must hold for everyone who downloads the project, and must not silently get worse.
The gate is keyword statistics over the shipped documents, so it gives the same answers on every machine and with every embedder; this test runs the real
documents and the real question file (knowledge/eval_oos.jsonl). If you change the gate or the word list, re-run scripts/eval_scope.py and update the doc."""
import json, pathlib
from collections import defaultdict
import pytest
from tbscreen import db, kv
from tbscreen.ai import kb as K

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _clear():
    with db.conn() as c: c.execute("DELETE FROM kb_chunks"); c.execute("DELETE FROM kb_docs"); c.execute("DELETE FROM internal_kv WHERE key='kb_embedder'")


@pytest.fixture(scope="module")
def scores(tmp_path_factory):
    mp = pytest.MonkeyPatch(); w = tmp_path_factory.mktemp("scope")
    for k_, v_ in dict(TBSCREEN_KB_DIR=str(w / "kb"), TBSCREEN_EMBED="hash", TBSCREEN_VECTOR="numpy").items(): mp.setenv(k_, v_)
    kv.reset_for_tests(); K.reset_for_tests(); _clear()                              # the test database is shared: start from an empty knowledge base
    k = K.get(); k.sync_dir()                                                         # keyword statistics only: no vectors needed
    rows = [json.loads(x) for x in (ROOT / "knowledge" / "eval_oos.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    res = defaultdict(lambda: [0, 0])
    for r in rows:
        ok = k.support(r["q"])["supported"] == bool(r["expect"]); res[(r["split"], r["category"])][0] += ok; res[(r["split"], r["category"])][1] += 1
    st = k.stats(); res["stats"] = (st["documents"], st["passages"])
    yield res; _clear(); K.reset_for_tests(); mp.undo()


def rate(res, split, cats):
    g = sum(res[(split, c)][0] for c in cats); n = sum(res[(split, c)][1] for c in cats); return g / n


def test_the_document_set_is_the_one_the_results_were_measured_on(scores):
    assert scores["stats"] == (163, 5408)


def test_unseen_split_keeps_its_published_results(scores):
    assert rate(scores, "test3", ["unrelated", "other_medicine"]) >= 0.96                                  # 29 of 30 published
    assert rate(scores, "test3", ["in_scope"]) >= 0.95                                                    # 24 of 25 published
    assert rate(scores, "test3", ["unrelated", "other_medicine", "tb_adjacent"]) >= 0.80                  # 45 of 55 published
    assert rate(scores, "test3", ["tb_adjacent"]) >= 0.60                                                 # 16 of 25 published: the known weak spot


def test_dev_split_keeps_its_published_results(scores):
    assert rate(scores, "dev", ["unrelated", "other_medicine"]) == 1.0
    assert rate(scores, "dev", ["in_scope"]) >= 0.90 and rate(scores, "dev", ["unrelated", "other_medicine", "tb_adjacent"]) >= 0.94


def test_unseen_tb_questions_get_an_answer_bearing_citation(scores):
    """knowledge/eval_tb_unseen.jsonl: TB questions the first 34 sources could not answer. A question counts when it is not refused AND one of the top 5 passages
    contains the answer (two or three evidence patterns together in one 300-character window; scripts/eval_citations.py). Measured with keyword search only (no vectors in this test): 87% and 87%."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("eval_citations", ROOT / "scripts" / "eval_citations.py"); src = (ROOT / "scripts" / "eval_citations.py").read_text(encoding="utf-8")
    ns = {"__name__": "eval_citations_lib", "__file__": str(ROOT / "scripts" / "eval_citations.py")}; exec(compile(src.replace("\nmain()\n", "\n"), "eval_citations", "exec"), ns)
    k = K.get(); rows = [json.loads(x) for x in (ROOT / "knowledge" / "eval_tb_unseen.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    got = defaultdict(lambda: [0, 0])
    for r in rows:
        sup = k.support(r["q"])["supported"]; hits = k.search(r["q"], 5, per_doc=2, use_cache=False)
        ok = sup and any(ns["answer_bearing"](r["evidence"], h["text"]) for h in hits); got[r["split"]][0] += ok; got[r["split"]][1] += 1
    assert got["A"][0] / got["A"][1] >= 0.80 and got["B"][0] / got["B"][1] >= 0.78                       # 87% and 87% published

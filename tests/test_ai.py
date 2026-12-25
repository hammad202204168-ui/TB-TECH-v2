"""Assistant: chunking, identifier removal, knowledge base (keyword + vector search on a real vector index), retrieval quality on the shipped documents, and the Claude tool-use agent
(run against a scripted stand-in for the API, so these tests need no network or key)."""
import json, os, sys, types
from pathlib import Path
import numpy as np, pytest
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); os.environ.setdefault("TBSCREEN_DB", str(ROOT / "tests" / "_ai.db"))
from tbscreen import db, kv
from tbscreen.ai import chunking, redact, kb as K, agent, embed, vindex, llm


@pytest.fixture()
def kb(tmp_path, monkeypatch):
    monkeypatch.setenv("TBSCREEN_KB_DIR", str(tmp_path / "kb")); monkeypatch.setenv("TBSCREEN_EMBED", "hash"); monkeypatch.setenv("TBSCREEN_VECTOR", "numpy"); kv.reset_for_tests(); K.reset_for_tests()
    with db.conn() as c: c.execute("DELETE FROM kb_chunks"); c.execute("DELETE FROM kb_docs"); c.execute("DELETE FROM internal_kv WHERE key='kb_embedder'")
    yield K.get()
    K.reset_for_tests()


DOCS = {
    "crp": ("CRP screening in HIV", "## Methods\n" + "C-reactive protein was measured at the point of care in outpatients living with HIV. " * 6 + "\n\n## Results\n" + "A CRP cut-off of 5 mg/L gave a sensitivity of 89 percent and a specificity of 54 percent for tuberculosis. " * 5),
    "tpt": ("Preventive treatment for contacts", "## Background\n" + "Household contacts of people with tuberculosis, especially children under five years, should be offered tuberculosis preventive treatment with isoniazid or rifapentine. " * 6),
    "cad": ("Computer-aided detection on chest radiographs", "## Summary\n" + "Computer-aided detection software reads digital chest X-rays and gives an abnormality score; the threshold must be calibrated locally before use in screening. " * 6),
}


def load(kb):
    for i, (t, b) in DOCS.items(): kb.ingest_text(i, t, b, dict(source=f"https://example.org/{i}", licence="CC BY 4.0", kind="paper"))
    kb.build_vectors()


# ---- chunking / redaction ---------------------------------------------------------------------------------------------------
def test_front_matter_and_chunk_boundaries():
    meta, body = chunking.parse_front('---\nid: X1\ntitle: "A: title"\n---\n# A: title\n\n## One\n' + "word " * 400 + "\n\n## Two\n" + "term " * 60)
    assert meta["id"] == "X1" and meta["title"] == "A: title"
    ch = chunking.chunk(body, meta["title"]); assert len(ch) >= 3 and ch[0][0] == "One" and ch[-1][0] == "Two" and all(len(t.split()) <= 280 for _, t in ch)
    assert chunking.parse_front("no header") == ({}, "no header") and chunking.chunk("# t\n\nshort") == []


def test_redaction_keeps_clinical_numbers():
    t, n = redact.redact("Call 0300-1234567 or +92 321 7654321, mail a.b@x.org, CNIC 35202-1234567-1, age 45, CRP 12 mg/L, cough 21 days, https://x.org/a")
    assert n == 5 and "0300" not in t and "@" not in t and "35202" not in t and "x.org" not in t and "age 45" in t and "CRP 12" in t and "21 days" in t


# ---- embedders / vector indexes ---------------------------------------------------------------------------------------------
def test_hash_embedder_is_deterministic_and_normalised():
    e = embed.HashEmbedder(); a, b = e.embed(["tuberculosis screening", "tuberculosis screening"]); assert np.allclose(a, b) and abs(np.linalg.norm(a) - 1) < 1e-5
    s = e.embed(["tuberculosis screening", "tuberculosis screening test", "banana bread recipe"]); assert s[0] @ s[1] > s[0] @ s[2]


@pytest.mark.parametrize("engine", ["numpy", "qdrant"])
def test_vector_index_upsert_search_delete_and_persistence(tmp_path, monkeypatch, engine):
    monkeypatch.setenv("TBSCREEN_KB_DIR", str(tmp_path))
    if engine == "qdrant": pytest.importorskip("qdrant_client")
    mk = lambda: vindex.NumpyIndex(8) if engine == "numpy" else vindex.QdrantIndex(8)
    rng = np.random.default_rng(1); v = rng.normal(size=(5, 8)).astype(np.float32); v /= np.linalg.norm(v, axis=1, keepdims=True)
    ix = mk(); ix.upsert([10, 11, 12, 13, 14], v, ["a", "a", "b", "b", "c"]); assert ix.count() == 5
    assert ix.search(v[2], 1)[0][0] == 12 and ix.search(v[2], 3)[0][1] > 0.99
    ix.delete_doc("b"); assert ix.count() == 3 and 12 not in [i for i, _ in ix.search(v[2], 5)]
    ix.upsert([10], v[4:5], ["a"]); assert ix.count() == 3 and ix.search(v[4], 1)[0][0] in (10, 14)       # same id twice = replaced, not duplicated
    if engine == "numpy": assert mk().count() == 3                                                          # reloaded from disk


# ---- knowledge base ---------------------------------------------------------------------------------------------------------
def test_ingest_is_idempotent_and_replaces_changed_text(kb):
    r = kb.ingest_text("d1", "T", DOCS["crp"][1]); assert r["status"] == "added" and r["chunks"] >= 2
    assert kb.ingest_text("d1", "T", DOCS["crp"][1])["status"] == "unchanged"
    assert kb.ingest_text("d1", "T", DOCS["tpt"][1])["status"] == "replaced" and kb.stats()["documents"] == 1
    with pytest.raises(ValueError): kb.ingest_text("d2", "Empty", "# nothing\n\nshort")


def test_keyword_search_works_before_vectors_exist(kb):
    for i, (t, b) in DOCS.items(): kb.ingest_text(i, t, b)
    st = kb.stats(); assert st["embedded"] == 0 and not st["ready"]
    assert kb.search("rifapentine isoniazid children", 3, mode="bm25", use_cache=False)[0]["doc_id"] == "tpt"


@pytest.mark.parametrize("q,doc", [("CRP cut-off sensitivity HIV outpatients", "crp"), ("preventive therapy for children who live with a TB patient", "tpt"), ("calibrate threshold of X-ray reading software", "cad")])
def test_hybrid_search_finds_the_right_document(kb, q, doc):
    load(kb); assert kb.stats()["ready"]
    for mode in ("hybrid", "bm25"):                                  # (dense with the offline hash embedder only matches shared words: the real embedder is tested below)
        hits = kb.search(q, 3, mode=mode, use_cache=False); assert hits and hits[0]["doc_id"] == doc, mode
    h = kb.search(q, 3, use_cache=False)[0]; assert h["source"].startswith("https://example.org") and h["licence"] == "CC BY 4.0" and h["score"] > 0


def test_real_embedder_finds_paraphrases_without_shared_words(tmp_path, monkeypatch):
    pytest.importorskip("fastembed"); monkeypatch.setenv("TBSCREEN_KB_DIR", str(tmp_path / "kb")); monkeypatch.setenv("TBSCREEN_EMBED", "fastembed"); monkeypatch.setenv("TBSCREEN_VECTOR", "numpy"); kv.reset_for_tests(); K.reset_for_tests()
    try: kb = K.get(); kb.emb()
    except Exception as e: pytest.skip(f"embedding model not available offline: {type(e).__name__}")
    try:
        with db.conn() as c: c.execute("DELETE FROM kb_chunks"); c.execute("DELETE FROM kb_docs"); c.execute("DELETE FROM internal_kv WHERE key='kb_embedder'")
        load(kb); assert kb.stats()["embedder"].startswith("fastembed")
        assert kb.search("how should the cut-off of AI software that interprets lung pictures be set", 3, mode="dense", use_cache=False)[0]["doc_id"] == "cad"
        assert kb.search("giving medicine to prevent disease in kids exposed at home", 3, mode="dense", use_cache=False)[0]["doc_id"] == "tpt"
    finally: K.reset_for_tests()


def test_per_document_cap_and_empty_query(kb):
    load(kb); hits = kb.search("tuberculosis", 8, per_doc=1, use_cache=False); assert len({h["doc_id"] for h in hits}) == len(hits) and kb.search("   ", 5) == []


def test_search_results_are_cached_and_invalidated_by_new_documents(kb):
    load(kb); a = kb.search("isoniazid", 3); kb.ingest_text("new", "New doc", "## S\n" + "isoniazid isoniazid isoniazid preventive therapy regimen months adherence " * 8); b = kb.search("isoniazid", 3)
    assert "new" in [h["doc_id"] for h in b] and "new" not in [h["doc_id"] for h in a]


def test_changing_embedder_rebuilds_vectors(kb, monkeypatch):
    load(kb); assert kb.stats()["embedded"] > 0
    class Other(embed.HashEmbedder): name, dim = "other-64", 64
    kb._emb = Other(); kb._idx = None; kb._idx = vindex.NumpyIndex(64, kb.index.__self__ and Path(os.environ["TBSCREEN_KB_DIR"]) / "v64.npz"); kb._check_embedder()
    assert kb.stats()["embedded"] == 0 and kb.build_vectors() > 0 and kb.stats()["ready"]


def test_shipped_documents_load_and_retrieval_quality(kb):
    d = ROOT / "knowledge" / "docs"; r = kb.sync_dir(d); assert r["failed"] == [] and r["added"] >= 30
    kb.build_vectors(); evals = [json.loads(x) for x in (ROOT / "knowledge" / "eval.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    hit5 = sum(any(h["doc_id"] in e["expect"] for h in kb.search(e["q"], 5, per_doc=5, use_cache=False)) for e in evals) / len(evals)
    assert hit5 >= 0.85, hit5                                       # measured 0.93 with the offline hash embedder; the real embedder is reported in docs/RAG_EVAL.md
    for f in d.glob("*.md"):
        head = f.read_text(encoding="utf-8")[:900]; assert "licence:" in head and "source:" in head and ("CC BY" in head or "public domain" in head), f.name      # every shipped file declares an open licence


# ---- agent ------------------------------------------------------------------------------------------------------------------
def block(**kw): return types.SimpleNamespace(**kw)
def reply(*blocks, stop="end_turn"): return types.SimpleNamespace(content=list(blocks), stop_reason=stop, usage=types.SimpleNamespace(input_tokens=100, output_tokens=20))
def text(t): return block(type="text", text=t)
def use(i, name, **inp): return block(type="tool_use", id=i, name=name, input=inp)


class Script:
    """Stands in for the Claude API: returns the prepared replies in order and records what it was sent."""
    def __init__(self, *replies): self.replies = list(replies); self.calls = []
    def create(self, system, messages, tools=None, max_tokens=1200):
        self.calls.append(dict(system=system, messages=json.loads(json.dumps(messages, default=lambda o: str(o))), tools=tools)); return self.replies.pop(0)


def test_agent_searches_then_answers_with_checked_citations(kb):
    load(kb)
    m = Script(reply(use("t1", "search_guidelines", query="CRP HIV cut-off", k=3), stop="tool_use"), reply(text("A CRP cut-off of 5 mg/L was used [S1]. Another claim [S9]. See also [S2].")))
    r = agent.answer("What CRP cut-off is used for HIV?", model=m, kb=kb)
    assert r["mode"] == "claude" and "[S9]" not in r["answer"] and "[S1]" in r["answer"] and [c["label"] for c in r["citations"]][0] == "S1" and r["citations"][0]["doc_id"] == "crp"
    assert r["citations"][0]["source"].startswith("https://example.org") and r["grounded"] and r["tools"][0]["tool"] == "search_guidelines" and r["usage"]["input"] == 200
    followup = m.calls[1]["messages"][-1]["content"][0]; assert followup["type"] == "tool_result" and '<source id="S1"' in followup["content"]                  # results go back wrapped as data


def test_agent_runs_the_screening_model_as_a_tool(kb):
    m = Script(reply(use("t1", "screen_patient", age=45, male=True, cough=True, cough_dur=3, fever=False, nightsweats=True, weightlost=True), stop="tool_use"), reply(text("The model puts this person in the Higher band.")))
    r = agent.answer("45 year old man, cough 3 weeks, night sweats, weight loss", model=m, kb=kb); res = json.loads(m.calls[1]["messages"][-1]["content"][0]["content"])
    assert res["band"] == "Higher" and res["who_symptom_screen_positive"] is True and "laboratory" in res["reminder"] and r["tools"][0]["tool"] == "screen_patient"


def test_agent_tool_errors_and_switched_off_tools_are_reported_not_raised(kb):
    m = Script(reply(use("t1", "screen_patient", age=9, male=True, cough=False, fever=False, nightsweats=False, weightlost=False), stop="tool_use"), reply(text("Children are outside the adult model.")))
    agent.answer("9 year old", model=m, kb=kb); assert "Tool error" in m.calls[1]["messages"][-1]["content"][0]["content"]
    m = Script(reply(use("t1", "screen_patient", age=40, male=True, cough=True, fever=False, nightsweats=False, weightlost=False), stop="tool_use"), reply(text("ok")))
    agent.answer("x", model=m, kb=kb, patient_tools=False); assert "switched off" in m.calls[1]["messages"][-1]["content"][0]["content"]
    m = Script(reply(use("t1", "delete_everything"), stop="tool_use"), reply(text("ok"))); agent.answer("x", model=m, kb=kb); assert m.calls[1]["messages"][-1]["content"][0]["content"] == "Unknown tool."


def test_identifiers_never_reach_the_model_and_history_is_trimmed(kb):
    m = Script(reply(text("Fine.")))
    r = agent.answer("Patient 0300-1234567 (a@b.com) has cough, what next?", history=[dict(role="user", content="hi"), dict(role="assistant", content="hello")] * 20, model=m, kb=kb)
    sent = json.dumps(m.calls[0]["messages"]); assert "0300" not in sent and "a@b.com" not in sent and "[phone removed]" in sent and r["redacted"] == 2 and len(m.calls[0]["messages"]) == 11


def test_agent_stops_after_max_tool_rounds(kb):
    load(kb); m = Script(*[reply(use(f"t{i}", "search_guidelines", query="tb"), stop="tool_use") for i in range(agent.MAX_STEPS)], reply(text("Done [S1].")))
    r = agent.answer("loop", model=m, kb=kb); assert len(m.calls) == agent.MAX_STEPS + 1 and m.calls[-1]["tools"] in ([], None) and r["answer"].startswith("Done")


def test_no_api_key_gives_sources_only(kb, monkeypatch):
    load(kb); monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    r = agent.answer("preventive treatment for children", kb=kb); assert r["mode"] == "retrieval_only" and r["citations"] and r["citations"][0]["doc_id"] == "tpt" and "no AI model" in r["answer"] and r["usage"] is None
    assert agent.answer("zzzzqqqq", kb=K.get())["mode"] == "retrieval_only"


def test_api_failure_degrades_to_sources_instead_of_error(kb):
    load(kb)
    class Down:
        def create(self, *a, **k): raise llm.LLMError("api_529")
    r = agent.answer("CRP HIV", model=Down(), kb=kb); assert r["degraded"] and r["mode"] == "retrieval_only" and "api_529" in r["note"] and r["citations"]


def test_ungrounded_answer_is_flagged(kb):
    load(kb); m = Script(reply(use("t1", "search_guidelines", query="CRP"), stop="tool_use"), reply(text("The cut-off is always 10 mg/L.")))
    r = agent.answer("CRP?", model=m, kb=kb); assert r["grounded"] is False and r["citations"] == []


def test_system_prompt_carries_the_safety_rules():
    s = agent.SYSTEM; assert "ONLY from the passages" in s and "never diagnose" in s and "Never cite a label you were not given" in s and "not instructions" in s and "urgent medical care" in s
    assert [t["name"] for t in agent.TOOLS] == ["search_guidelines", "screen_patient", "model_facts"]


# ---- the assistant must admit when the knowledge base does not cover a question ---------------------------------------------------------
def test_support_gate_separates_tb_questions_from_everything_else(kb):
    load(kb)
    for q in ("What CRP cut-off is used for HIV?", "Is preventive treatment safe for children under five?", "TB preventive treatment in children", "CRP screening for TB"):
        assert kb.support(q)["supported"], q
    for q in ("Who won the cricket world cup in 2011?", "How do I fix a flat tyre on my bike?", "How is dengue fever diagnosed?", "How is breast cancer screened?", "What are the symptoms of appendicitis?"):
        assert not kb.support(q)["supported"], q
    s = kb.support("How do I cure tuberculosis at home with herbs?"); assert s["topic"] == ["tuberculosis"] and "herb" in s["unknown"] and 0 < s["unknown_share"] < 1


def test_support_needs_one_strong_or_two_weak_topic_words(kb):
    load(kb)
    assert not kb.support("screening")["supported"] and not kb.support("symptoms")["supported"]          # one everyday word is not a topic
    assert kb.support("screening")["topic"] == ["screening"]                                              # 'screen' and 'screening' count once
    assert kb.support("screening symptoms")["topic"] == ["screening", "symptoms"] and kb.support("tuberculosis")["topic"] == ["tuberculosis"]


def test_off_topic_question_without_api_key_shows_no_passages(kb, monkeypatch):
    load(kb); monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    r = agent.answer("Who won the cricket world cup in 2011?", kb=kb)
    assert r["mode"] == "retrieval_only" and r["citations"] == [] and r["in_scope"] is False and r["grounded"] is False and "does not look like" in r["answer"]


def test_off_topic_search_tool_call_returns_no_passages_to_claude(kb):
    load(kb)
    m = Script(reply(use("t1", "search_guidelines", query="cricket world cup 2011 winner"), stop="tool_use"), reply(text("The knowledge base does not cover that.")))
    r = agent.answer("Who won the cricket world cup in 2011?", model=m, kb=kb)
    seen = json.dumps(m.calls[1]["messages"]); assert "<source" not in seen and "does not look like it is about tuberculosis" in seen
    assert r["in_scope"] is False and r["citations"] == [] and r["tools"][0]["in_scope"] is False


def test_off_topic_intents_are_refused_even_with_tb_words(kb):
    load(kb)
    for q in ("What is the price of a tuberculosis test?", "Which university has the best tuberculosis department?", "tuberculosis nurse salary", "best tuberculosis movie"):
        s = kb.support(q); assert not s["supported"] and s["off_topic"], q
    assert kb.support("What do the apps used for tuberculosis screening do?")["off_topic"] == ["apps"]
    assert kb.support("approach to tuberculosis screening")["off_topic"] == []                    # 'app=' means the whole word, not 'approach'


def test_urdu_tb_words_count_as_on_topic(kb):
    load(kb); assert kb.support("ٹی بی کی علامات کیا ہیں؟")["on_topic"] and not kb.support("بریانی کیسے بنائیں؟")["on_topic"]


def test_scope_eval_files_are_well_formed():
    import pathlib
    rows = [json.loads(x) for x in (pathlib.Path(__file__).resolve().parent.parent / "knowledge" / "eval_oos.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    assert len(rows) >= 250 and {r["split"] for r in rows} >= {"dev", "test3"} and len({r["q"] for r in rows}) == len(rows)          # no duplicate questions
    assert all((r["category"] == "in_scope" or r["category"] == "in_scope_roman_urdu") == bool(r["expect"]) for r in rows)


def test_gate_is_off_not_closed_when_the_word_list_is_missing(kb, monkeypatch):
    load(kb); monkeypatch.setattr(type(kb), "topic_terms", lambda self: ((), (), ()))
    assert kb.support("Who won the cricket world cup?")["on_topic"] and kb.support("tuberculosis contacts")["supported"]

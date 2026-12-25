# The assistant: RAG, agent, MCP, fine-tuning

## Knowledge base
`python scripts/fetch_knowledge.py` downloads open-licence documents listed in `knowledge/sources.json` into `knowledge/docs/` (28 CC BY papers from Europe PMC, 6 CDC pages). Licences are checked per document; WHO guidelines (CC BY-NC-SA) are opt-in with `--who`. The app indexes them at start-up (job `kb_sync`, safe to repeat; unchanged documents are skipped by hash). Admins can upload `.md`, `.txt`, `.pdf` at `/api/assistant/kb/ingest`.

## Retrieval quality
`python scripts/eval_rag.py --md docs/RAG_EVAL.md` (30 questions written from the documents' abstracts). With the real embedder: hybrid hit@1 0.90, hit@5 1.00, MRR 0.94; BM25 alone hit@5 0.97. Caveat in the report: this measures finding the right *document*, not whether a written answer is right.

**Out-of-scope questions.** A keyword gate (`KnowledgeBase.support`, words in `knowledge/topic_terms.txt`) stops the assistant from citing "something close" for questions the 163 sources cannot answer: unseen test 45/55 refused, 24/25 in-scope kept; TB-flavoured questions that are not in the sources are the weak spot (64 %). Details and limits: [SCOPE_EVAL](SCOPE_EVAL.md).

## Agent
Claude gets three tools: `search_guidelines`, `screen_patient` (the app's own model; can be switched off), `model_facts`. Rules in the system prompt: cite `[S#]`, say when the sources do not answer, no diagnosis, no doses. In code: citation labels that were not retrieved are removed, and the answer is marked `grounded` only if it cites a retrieved source. Without a key, or if the API fails, the user gets the best matching quotes instead of an error.
Not verified here: calls to the live Claude API (no key was available). The agent loop is tested against a scripted stand-in for the API client.

## MCP server
```bash
python -m tbscreen.mcp_server            # stdio
python -m tbscreen.mcp_server --http     # streamable HTTP
```
Claude Desktop (`claude_desktop_config.json`):
```json
{"mcpServers": {"tbtech": {"command": "python", "args": ["-m", "tbscreen.mcp_server"], "cwd": "C:/path/to/TB-TECH-v2"}}}
```
Tools: `search_guidelines`, `screen_patient`, `model_facts`. Resource: `tbtech://source/{doc_id}`.

## Fine-tuning
Claude cannot be fine-tuned with this repo. `scripts/build_sft_data.py` builds 417 train / 54 test examples (split by document) that teach a small open model the *format* (cite, or say the sources do not answer); `scripts/finetune_lora.py` trains a LoRA adapter and reports the citation rate before and after. The trainer has not been run (no GPU here). The examples are extractive, so the result learns format, not medicine.

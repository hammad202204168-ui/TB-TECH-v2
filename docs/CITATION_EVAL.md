# Does an unseen TB question get a real, answer-bearing citation?

The user-facing goal: for a TB question the first 34 sources could not answer, the assistant should cite a passage that actually contains the answer.

![Unseen TB questions: answer-bearing citation, 34 vs 163 sources](unseen_results.png)

## Method
- `knowledge/eval_tb_unseen.jsonl`: 46 questions (set A) written before the knowledge base was expanded, and 30 questions (set B) written afterwards on different sub-topics. Each lists 2-3 regular expressions; a passage is **answer-bearing** only if all of them match inside one 300-character window (`scripts/eval_citations.py`). This is automatic and approximate: it checks that the right text is cited, not that a written answer is correct.
- Knowledge base grown with `scripts/discover_knowledge.py` (Europe PMC query per topic, open-access, plain CC BY licence, 2018+) and `scripts/fetch_knowledge.py`: 34 -> 163 documents, 971 -> 5,408 passages. Papers under other licences (e.g. MDPI wording) are refused by the fetcher. Three obviously off-topic hits were removed by hand.

## Results (keyword + hash embedding, as in CI)
| set | not refused | answer-bearing in top 5 | in top 1 | cited and answered |
|---|---|---|---|---|
| A, 34 documents (before) | 87% | 57% | 33% | 54% |
| A, 163 documents | 98% | 87% | 70% | 87% |
| B, 163 documents (written after the fetch) | 100% | 83% | 57% | 83% |

Keyword-only search gives A 87% / B 87%. Misses are mostly ranking (an answer-bearing passage exists in the knowledge base but is not in the top 5); one question (BCG efficacy figure) has no answer-bearing passage.

## Honest limits
- **Not 100%.** About 1 in 6 unseen TB questions still gets no answer-bearing passage in the top 5.
- Topic list used to find papers was written from set A's questions, so A is optimistic; B is the fairer number. B's misses were looked at afterwards, so B is now a development set too.
- The real embedder (bge-small) could not be downloaded in the build sandbox, so hybrid retrieval with real embeddings was not measured here (the earlier 30-question eval, hit@5 = 1.00, was). The Claude answer path was never run live (no API key).
- Regex evidence is a proxy. A person should still read the cited passage.

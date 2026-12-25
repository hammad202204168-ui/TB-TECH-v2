# Retrieval evaluation

30 questions written from the abstracts of the shipped documents (the first 34 documents, 971 passages; the knowledge base now has 163, see CITATION_EVAL.md). Embedder: `fastembed-bge-small-en-v1.5`; vector index: `qdrant`.

| search | hit@1 | hit@3 | hit@5 | MRR |
|---|---|---|---|---|
| bm25 | 0.73 | 0.87 | 0.97 | 0.82 |
| dense | 0.90 | 1.00 | 1.00 | 0.95 |
| hybrid | 0.90 | 0.97 | 1.00 | 0.94 |

A hit means one of the top passages comes from a document that answers the question. Questions were written from the same abstracts the documents contain, so this measures whether search finds the right document, not whether the final answer is correct.

**Missed by bm25 (top 5):**
- What advances are there in diagnosing and treating tuberculosis in children?

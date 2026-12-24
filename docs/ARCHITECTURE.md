# Architecture

```
 browser (single page, EN/UR)                     Claude Desktop / other MCP clients
        |  HTTPS                                           |  stdio or HTTP
   [ nginx / Ingress ]  rate limit, TLS, load balancing    |
        |                                                  |
   +----+-----+----+-----+            +--------------------+---------+
   | API pod 1 | API pod 2 | ...      |  tbscreen.mcp_server         |
   | FastAPI   | FastAPI   |          +--------------------+---------+
   +----+------+-----+-----+                               |
        |            |   enqueue                           |
        |            +----------> [ Redis ] <---- workers (python -m tbscreen.worker)
        |  cache, shared rate limit, queue                 |
        |                                                  |
        +---> SQLite (WAL) on a shared volume  <-----------+   screening records, users, jobs, KB metadata
        +---> Qdrant (vectors)                              <--  RAG index (embedded mode without a server)
        +---> Claude API (only with ANTHROPIC_API_KEY)
   Prometheus scrapes /api/metrics -> Grafana, alerts
```

## Parts and why
| Part | What | Why this choice |
|---|---|---|
| Clinical model | Sign-constrained logistic regression in 4 tiers, JSON coefficients | Small data (117 TB cases): a simple, inspectable model beat nothing fancier on unseen-country data; see `docs/MODEL_CARD.md` |
| Auth | scrypt + JWT (HS256), rotating refresh tokens, roles | No external identity service needed; PINs kept for old deployments |
| Rate limit | Token bucket; Lua script in Redis, in-process otherwise | Atomic across replicas; groups `ai`, `auth`, default |
| Cache | `tbscreen.kv`: Redis or memory; fails open | A cache outage must never block a screening |
| Queue | Redis lists + delayed zset + processing list, retry with back-off, dead-letter; SQLite fallback | At-least-once with visibility timeout; handlers are idempotent |
| RAG | Chunks (section-aware) -> BM25 + dense (bge-small) -> reciprocal-rank fusion | Hybrid beats either alone on exact terms *and* paraphrases (see `docs/RAG_EVAL.md`) |
| Agent | Claude tool-use loop, max 5 steps; answers must cite `[S#]`; invented labels are stripped | Grounding is enforced in code, not only in the prompt |
| Observability | JSON logs with request ids, Prometheus text format, alerts | `deploy/alerts.yml`, `deploy/grafana/` |

## Scaling, honestly
- **API:** stateless apart from SQLite and the embedded vector store. Add replicas freely *if* they share the SQLite file (same machine, or a ReadWriteMany volume) and Qdrant runs as a server (`QDRANT_URL`).
- **SQLite limit:** one writer at a time, and network file systems need working locks. Tens of screenings per second are fine; beyond that, or across several nodes with block storage, move `tbscreen/store.py` and `db.py` to PostgreSQL. This is the known next step, not done here.
- **Worker:** run several; the queue hands each job to one of them. Do not run two embedded-Qdrant processes on one folder.
- **Redis:** one instance with AOF. It is a cache and a queue, not the source of truth: losing it loses queued jobs not yet persisted, never patient records.

# Does the assistant know what it does not know?

> **Update 8.2.0:** the knowledge base grew from 34 to 163 documents. Numbers below were measured on the 34-document version; the current ones are in the last section. A passage-level coverage test was added because whole papers made the document-level test too easy.

A reader of our LinkedIn post suggested: *"Add questions your 34 sources cannot answer and watch whether the assistant admits it or cites something close."*
We ran that test. **Before this change the answer was: it cited something close, every time.** Search always returns the nearest passages, so "who won the cricket world cup?"
came back with five tuberculosis passages (all 12 trial questions, 0 refused).

## What was added (8.1.1)
A scope gate, `KnowledgeBase.support(question)`, in front of every knowledge-base search (Claude's `search_guidelines` tool and the no-API-key mode). It is plain keyword statistics, so it does not depend on the embedder:

1. **Topic words** - one strong word (tuberculosis, sputum, radiograph, rifampicin, CRP ...) or two different weak words (screening + symptoms ...) from [`knowledge/topic_terms.txt`](../knowledge/topic_terms.txt). English and Urdu.
2. **Off-topic intents** - price, salary, insurance, university, app, movie, stock ... refuse the question even when TB words surround them.
3. **Unknown-word share** - at most half of the question (weighted by rarity) may consist of words found nowhere in the knowledge base.
4. **One document** must contain at least 45 % of the remaining (non-topic) words.

When the gate says no: the assistant shows **no passages**, `in_scope: false`, and says what it can answer. With Claude connected, the tool result tells the model the knowledge base cannot answer, and the system prompt already forbids answering from memory.

## Results (`python scripts/eval_scope.py`)
Questions are in [`knowledge/eval_oos.jsonl`](../knowledge/eval_oos.jsonl). Every in-scope question lists the document that answers it; out-of-scope questions were checked with `grep` against the 34 documents (this caught one wrong label: a "Did Chopin die of TB?" question the sources do answer).

| split | category | correct | of | rate |
|---|---|---|---|---|
| **test3 (unseen)** | unrelated (sport, cooking, tech ...) refused | 15 | 15 | 100% |
| **test3 (unseen)** | other medicine (gout, measles, epilepsy ...) refused | 15 | 15 | 100% |
| **test3 (unseen)** | **TB-flavoured but not in the sources** refused | 15 | 25 | **60%** |
| **test3 (unseen)** | in-scope questions kept | 25 | 25 | 100% |
| **test3 (unseen)** | **all out-of-scope refused** | 45 | 55 | **82%** |
| dev | all out-of-scope refused | 125 | 134 | 93% |
| dev | in-scope kept | 97 | 100 | 97% |

Baseline before the gate: 0 % of out-of-scope questions refused.

## How honest is "unseen"?
- The gate was first set on a **dev** set. Two further test sets (`test`, `test2`) were then written and scored once each; they showed the same weakness (TB-flavoured questions, 42-50 % caught). We then fixed the gate and moved both into **dev**, so their numbers (now part of the dev row) are *not* unseen.
- **test3** was written afterwards and scored once, with the final settings. It is the only unseen number, and it was written by the same person who wrote the gate, so treat it as an honest estimate and not as independent proof. A few of its words overlap with the intent list.
- 3 Roman-Urdu in-scope questions are in dev (2 of 3 kept). Roman Urdu is not really supported by the keyword gate; Claude translates the query to English before it searches, so with a key connected this is not a problem.

## What it cannot do
- **Questions that look like TB questions but are not in the sources** are the hard case: "How much does a TB drug course cost in India?", "Are TB patients allowed to drive a truck?", "How many beds does a TB ward need?". 10 of 25 got through on test3. Word statistics cannot tell these apart from real questions. Two things catch them: the Claude system prompt ("if the passages do not answer the question, say so"; **not yet tested with a live key**) and a learned relevance score from the real embedder (needs the `bge-small` model, which could not be downloaded in the build environment, so it was not calibrated).
- A gate can also refuse a real question that uses unusual wording (3 of 100 dev questions). With Claude connected the tool result says to search again with TB-specific English terms.
- The numbers above come from 34 documents and a few hundred questions written by one person. They are a regression test and an honest estimate, not a guarantee.

## After the knowledge base grew to 163 documents (8.2.0)
With more documents the document-level test (item 4) passes almost everything, so a **passage-level** test was added: at least 50 % (by rarity) of the non-topic question words must occur in ONE passage (`PASSAGE_COVER_MIN`, chosen from a threshold sweep on dev and test3; test3 was therefore already seen). Hyphenated words are split ('post-TB'). `knowledge/eval_oos.jsonl` was re-checked: one question became answerable (TB vaccine candidates in phase 3, now in-scope) and one ambiguous row was dropped (diet and TB).

| split | out-of-scope refused | in-scope kept |
|---|---|---|
| test3 | 45 / 55 (82%): unrelated 15/15, other medicine 14/15, TB-flavoured 16/25 (64%) | 24 / 25 |
| dev | 127 / 132 (96%) | 93 / 101 (92%) |

In-scope questions that fail now are mostly ones with many technical words in one sentence (X-ray AI thresholds, active case finding in India).

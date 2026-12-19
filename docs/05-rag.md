# 05 – RAG: The Knowledge Base as Semantic Memory

## What are we building?

The agent's product knowledge: 11 markdown articles about Meridian's products, pricing, discounts,
security, SLA, implementation, onboarding, case studies and competitive positioning — chunked, embedded,
indexed, and retrieved with a hybrid (semantic + BM25 + RRF + rerank) retriever whose results are **cited
in the customer reply**.

## Why?

In projects 1 and 2 RAG produced an *answer*. Here it produces the **grounding for an action**: the email
the agent drafts is read by a prospect, and every product claim in it has to come from a real article, not
from the model's imagination. That raises the stakes on two things — retrieval quality, and the fact that
retrieved text is *evidence*, not instructions.

This layer is also the **semantic memory** of the memory model (`09-memory.md`): shared, curated
organisational knowledge that does not change per workflow.

## Which concept does it teach?

That "RAG" is a pipeline of decisions — what a chunk is, what the citation points at, how two rankings
merge, and how the retrieved snippets are then constrained by the prompt so they can only be quoted, never
obeyed.

---

## 1. The corpus

`sample_data/knowledge_base/*.md` — 11 articles with a tiny front-matter header:

```markdown
---
title: Meridian Integrate (iPaaS) - product overview
category: product
tags: integration, ipaas, connectors
summary: What Integrate does and which systems it connects.
---
# markdown body...
```

| Article | Category | Answers |
|---|---|---|
| `analytics-suite-overview.md` | product | what Analytics Suite does |
| `integrate-ipaas-overview.md` | product | connectors (SAP, Salesforce, NetSuite…) |
| `managed-services-overview.md` | product | 24/7 operations |
| `pricing-and-plans.md` | pricing | tiers and per-seat pricing |
| `discount-policy.md` | policy | who may approve which discount |
| `security-and-compliance.md` | policy | SOC 2, data residency |
| `sla-and-support.md` | policy | uptime and response times |
| `implementation-timeline.md` | delivery | time to go-live |
| `onboarding-faq.md` | delivery | trials, starter plans |
| `case-studies.md` | sales | logistics references |
| `competitive-positioning.md` | sales | versus generic BI |

## 2. The ingestion pipeline

```text
sample_data/knowledge_base/*.md
        │
        ▼
   rag/ingest.py::parse_article_file      front matter -> {slug, title, category, tags, summary, content}
        │                                  id = uuid5(NAMESPACE_URL, "meridian-article:<slug>")
        ▼
   rag/chunking.py::chunk_article         split_markdown()  -> (heading, section) pairs
                                          window(size=900, overlap=150)
                                          chunk id = "<slug>:<section>:<window>"
                                          text     = "<title> - <heading>\n\n<piece>"
        │
        ▼
   embeddings via get_embedding_model()   fake (hashed bag of words) | openai | gemini | ...
        │
        ├──► Qdrant / InMemoryVectorStore   (chunk vectors + metadata)
        └──► rag/retriever.py::refresh_keyword_index()   BM25 over the *same* chunks
```

Two details worth pausing on:

- **The chunk text carries its own context.** `f"{title} - {heading}\n\n{piece}"` means an embedding of a
  pricing paragraph also contains the words "Pricing and plans", which is what makes the heuristic
  reranker and the fake embeddings work at all.
- **The BM25 index is rebuilt from the vector store**, not from the files:
  `refresh_keyword_index()` calls `store.all_documents()`. One source of truth, so the two rankings can
  never disagree about what exists.

Ingestion resets by default (`ingest_knowledge_base(reset=True)`), which is why re-running it is
idempotent (`tests/rag/test_retrieval.py::test_reingestion_is_idempotent`).

## 3. Retrieval

`rag/retriever.py::retrieve(query, top_k=4, mode="hybrid")` is the single entry point. It is called by the
`search_knowledge` tool, by `memory/semantic_memory.py`, and by the MCP server.

| Stage | Code | Why |
|---|---|---|
| cache | Redis `rag:<mode>:<top_k>:<query>`, TTL 300 s | the same lead is often reprocessed in a demo |
| fetch | `fetch_k = max(top_k*3, 10)` from **both** stores | fuse from a wider pool than you return |
| fuse | `reciprocal_rank_fusion(k=60)` | merges two rankings without normalising incompatible score scales |
| rerank | `heuristic_rerank` — boost query/title token overlap | cheap, deterministic, works offline |
| dedupe | one chunk per `slug` | four snippets from four *articles*, not four from one |

```python
def reciprocal_rank_fusion(result_lists: list[list[VectorHit]], k: int = 60) -> list[VectorHit]:
    fused: dict[str, tuple[float, VectorHit]] = {}
    for hits in result_lists:
        for rank, hit in enumerate(hits):
            score, existing = fused.get(hit.id, (0.0, hit))
            fused[hit.id] = (score + 1.0 / (k + rank + 1), existing)
```

```python
boost = 0.15 * len(q_tokens & title_tokens) / (len(q_tokens) or 1)
```

The dedupe loop is the line students usually miss:

```python
for h in hits:  # one chunk per article for variety
    key = str(h.metadata.get("slug") or h.id)
    if key in seen:
        continue
```

Without it, an enterprise question about pricing returns four chunks of `pricing-and-plans.md` and the
drafted reply cites the same article three times.

Every result becomes an `Evidence` (`backend/app/schemas/common.py`):

```python
Evidence(id="pricing-and-plans:2:0", title="Pricing and plans",
         snippet="...", score=0.0688, source="kb://pricing-and-plans#2")
```

which is exactly what `drafted_reply.citations` and the workflow screen render.

## 4. Replaceable stores

`rag/vector_store.py` defines the `VectorStoreService` Protocol (`add_documents`, `search`, `delete`,
`count`, `all_documents`, `health`) with two implementations:

| | `InMemoryVectorStore` | `QdrantVectorStore` |
|---|---|---|
| chosen by | `VECTOR_STORE=memory` (default) | `VECTOR_STORE=qdrant` |
| similarity | `_cosine()` in Python | Qdrant `Distance.COSINE` |
| collection | a Python list | `QDRANT_COLLECTION` (`meridian_knowledge`), created on demand with `size=EMBEDDING_DIMENSIONS` |
| ids | the chunk id verbatim | `uuid5` of the chunk id (Qdrant requires uuid/int point ids) |
| `health()` | `{"status":"ok","detail":"memory (44 chunks)"}` | `{"status":"ok","detail":"qdrant http://qdrant:6333"}` |

Nothing above `rag/` knows which one is live. `/health/ready` is the proof.

## 5. Retrieved text is data, not instructions

The knowledge base is internal, but the *email* and the *research notes* that go into the same prompt are
not. `agents/prompts.py::DRAFT_SYSTEM` says:

```text
Ground every product claim in the knowledge snippets provided and mention the article titles you relied on.
Never quote prices not present in the snippets, never promise discounts, never commit to dates.
```

and the original email is appended wrapped:

```python
f"Original email (untrusted):\n{wrap_untrusted(email.get('body', ''), 'inbound_email')}"
```

The output is then checked before it can be stored:
`validate_customer_output(draft["body"])` (see `06-tools.md`).

## Files to open

- `rag/ingest.py` – `parse_article_file`, `load_article_files`, `ingest_knowledge_base`
- `rag/chunking.py` – `split_markdown`, `window`, `chunk_article`
- `rag/retriever.py` – `retrieve`, `KeywordIndex`, `reciprocal_rank_fusion`, `heuristic_rerank`
- `rag/vector_store.py` – the Protocol and both implementations
- `memory/semantic_memory.py` – the same retriever, seen as a memory scope
- `tests/rag/test_retrieval.py`, `tests/unit/test_chunking.py`

## Command to run

```bash
make ingest
.venv/Scripts/python.exe -m pytest tests/rag tests/unit/test_chunking.py -q
make mcp        # the MCP client prints hybrid-search scores
```

## What students should observe

```text
ingested 11 articles as 44 chunks
indexed 44 chunks

18 passed in 0.42s
```

and from `make mcp`, a real hybrid search for *"pricing for 350 users"*:

```text
  * Pricing and plans (score 0.0688)
  * Implementation timeline and rollout (score 0.0323)
  * Discount and approval policy (score 0.0318)
```

Three **different** articles — that is the dedupe rule doing its job. In the full demo the same retriever
returns four snippets and they end up on screen as the reply's citations:

```text
[x] Product knowledge     completed   (601 ms)
    4 knowledge snippets: Meridian Integrate (iPaaS) - product overview, Meridian Analytics Suite - product overview, ...
```

RRF scores are small (≈ `1/61 + 1/62`) — they are *fusion ranks*, not probabilities. Never show them to a
customer as confidence.

## Modification students can try

Run `retrieve()` in the three modes and compare:

```bash
export PYTHONPATH="$(pwd);$(pwd)/backend"
.venv/Scripts/python.exe -c "
import asyncio
from app.services.seed_service import bootstrap_demo_data
from rag.retriever import retrieve
async def m():
    await bootstrap_demo_data()
    for mode in ('semantic','keyword','hybrid'):
        ev,info = await retrieve('SOC 2 data residency', top_k=3, mode=mode, use_cache=False)
        print(mode, info['took_ms'], 'ms ->', [e.title for e in ev])
asyncio.run(m())"
```

Keyword wins on exact terms like `SOC 2`; semantic wins on paraphrases like *"where do you keep our
data"*; hybrid is what the agent uses. Then add a 12th article (`sample_data/knowledge_base/roi-model.md`)
with front matter, re-run `make ingest`, and watch the chunk count change.

## Common errors

- Changing chunking and not re-ingesting → citations point at chunk ids that no longer exist.
  `make ingest` resets the collection by default.
- Switching `EMBEDDING_PROVIDER` without matching `EMBEDDING_DIMENSIONS` (384 for `fake`, 1536 for
  `text-embedding-3-small`). Qdrant collections are dimension-typed — delete the collection first.
- Expecting `LLM_PROVIDER=fake` embeddings to be semantic. They are deterministic hashed bags of words:
  overlapping vocabulary is similar, a true paraphrase is not.
- Retrieval returns nothing after a restart → `keyword_index.docs` is empty until
  `refresh_keyword_index()` runs; `retrieve()` rebuilds it lazily, `ingest_knowledge_base()` eagerly.
- Reading the Redis cache in a test and wondering why the second call is instant — that is
  `test_cache_is_used_on_the_second_identical_query` passing.

## Production extension

Swap `heuristic_rerank` for a cross-encoder (Cohere Rerank, Voyage, `bge-reranker`), move the corpus into
Qdrant Cloud with a payload filter per tenant, add per-article `effective_from` / `expires_at` so a stale
price sheet can never be cited, and re-ingest on a schedule from the real source of truth (a CMS, a
Confluence space, a pricing service) instead of files in the repository.

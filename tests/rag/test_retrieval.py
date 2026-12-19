"""Knowledge retrieval (semantic + BM25 + RRF + rerank) over the Meridian knowledge base."""

from __future__ import annotations

import pytest

from rag.ingest import ingest_knowledge_base
from rag.retriever import keyword_index, reciprocal_rank_fusion, refresh_keyword_index, retrieve
from rag.vector_store import VectorHit, get_vector_store

# The three canonical product questions an inbound sales email asks.
EXPECTED = [
    ("Are you SOC 2 certified and where is our data stored?", "Security and compliance"),
    (
        "What connectors does Meridian Integrate have for SAP and Salesforce?",
        "Meridian Integrate (iPaaS) - product overview",
    ),
    ("What is the uptime SLA and the support response time?", "SLA and support tiers"),
]

EXTRA = [
    ("How long does implementation take before go-live?", "Implementation timeline and rollout"),
    ("What discount can we get for a three year deal?", "Discount and approval policy"),
    ("Is there a free trial or a starter plan?", "Onboarding FAQ"),
    ("Do you have customer case studies in logistics?", "Customer case studies"),
    ("How do you compare to generic BI tools?", "Competitive positioning"),
    ("Managed services with 24/7 operations", "Meridian Managed Services - overview"),
]


@pytest.mark.parametrize(("query", "expected_title"), EXPECTED)
async def test_expected_product_article_is_returned(query, expected_title):
    evidence, info = await retrieve(query, top_k=3, use_cache=False)
    titles = [e.title for e in evidence]
    assert expected_title in titles, titles
    assert info["mode"] == "hybrid" and info["cache"] == "miss"


async def test_hit_rate_across_the_wider_question_set():
    hits = 0
    for query, expected_title in EXPECTED + EXTRA:
        evidence, _ = await retrieve(query, top_k=3, use_cache=False)
        hits += expected_title in [e.title for e in evidence]
    assert hits / len(EXPECTED + EXTRA) >= 0.8


async def test_evidence_is_citable():
    evidence, _ = await retrieve("pricing and plans for 350 seats", top_k=4, use_cache=False)
    assert evidence
    for item in evidence:
        assert item.id and item.title and item.snippet
        assert 0.0 <= item.score <= 2.0
        assert item.source.startswith("kb://")


async def test_results_are_deduplicated_by_article():
    evidence, _ = await retrieve("Meridian Analytics Suite dashboards", top_k=4, use_cache=False)
    titles = [e.title for e in evidence]
    assert len(titles) == len(set(titles))


async def test_semantic_and_keyword_modes_both_work():
    semantic, _ = await retrieve("what does it cost", top_k=3, mode="semantic", use_cache=False)
    keyword, _ = await retrieve("SOC 2", top_k=3, mode="keyword", use_cache=False)
    assert semantic and keyword
    assert "Security and compliance" in [e.title for e in keyword]


async def test_cache_is_used_on_the_second_identical_query():
    query = "cached question about the analytics suite"
    first, info1 = await retrieve(query, top_k=2)
    second, info2 = await retrieve(query, top_k=2)
    assert info1["cache"] == "miss" and info2["cache"] == "hit"
    assert [e.id for e in first] == [e.id for e in second]


def test_reciprocal_rank_fusion_rewards_agreement():
    a = [
        VectorHit(id="x", text="x", score=1.0, metadata={}),
        VectorHit(id="y", text="y", score=0.9, metadata={}),
    ]
    b = [
        VectorHit(id="y", text="y", score=1.0, metadata={}),
        VectorHit(id="z", text="z", score=0.5, metadata={}),
    ]
    fused = reciprocal_rank_fusion([a, b])
    assert fused[0].id == "y"  # ranked highly by both lists
    assert {h.id for h in fused} == {"x", "y", "z"}


async def test_keyword_index_mirrors_the_vector_store():
    count = await refresh_keyword_index()
    assert count == len(await get_vector_store().all_documents())
    assert len(keyword_index.docs) == count
    assert keyword_index.search("pricing tiers", top_k=3)


async def test_reingestion_is_idempotent():
    first = await ingest_knowledge_base()
    second = await ingest_knowledge_base()
    assert first == second >= 30
    assert len(await get_vector_store().all_documents()) == second

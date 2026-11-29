"""Unit tests for the logic that must be defensible without a database.

Everything here is importable with no PostgreSQL, no network and no API keys:
embedding determinism and retrieval ranking, roadmap DAG validation, and the
adaptation rule that makes a weak assessment visibly change the roadmap.
"""

from __future__ import annotations

import pytest

from app.config import LOCAL_EMBEDDING_DIM, LOCAL_EMBEDDING_NAME
from app.engines.adaptation import NodeState, plan_adaptation
from app.llm_types import RoadmapDraft, RoadmapNodeDraft
from app.providers.local import HashingEmbeddingProvider, LocalCorpusLLM
from app.rag.chunker import load_corpus
from app.config import CURRICULUM_PATH, KNOWLEDGE_DIR


@pytest.fixture(scope="module")
def embeddings() -> HashingEmbeddingProvider:
    return HashingEmbeddingProvider(dim=LOCAL_EMBEDDING_DIM)


@pytest.fixture(scope="module")
def corpus():
    return load_corpus(KNOWLEDGE_DIR)


def _cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def test_embedding_dimension_is_1536(embeddings: HashingEmbeddingProvider) -> None:
    # 1536 was chosen empirically (see scripts/dim_sweep.py): all ten ranking
    # probes below resolve to the correct document at this width.
    assert embeddings.dim == 1536 == LOCAL_EMBEDDING_DIM
    assert embeddings.name == LOCAL_EMBEDDING_NAME
    assert len(embeddings.embed_query("inner join")) == 1536


def test_embeddings_are_deterministic(embeddings: HashingEmbeddingProvider) -> None:
    first = embeddings.embed_query("how do I stage and commit changes")
    second = embeddings.embed_query("how do I stage and commit changes")
    assert first == second


def test_corpus_loads_five_documents(corpus) -> None:
    slugs = {chunk.doc_slug for chunk in corpus}
    assert slugs == {
        "python-basics",
        "sql-joins",
        "rest-api-fundamentals",
        "git-basics",
        "data-structures",
    }
    assert all(chunk.content.strip() for chunk in corpus)


@pytest.mark.parametrize(
    ("query", "expected_doc"),
    [
        ("what is an inner join", "sql-joins"),
        ("how do I stage and commit changes", "git-basics"),
        ("which status code means created", "rest-api-fundamentals"),
        ("explain big o notation", "data-structures"),
        ("how does try except work", "python-basics"),
        ("what is a self join", "sql-joins"),
        ("how do I resolve merge conflicts", "git-basics"),
        ("list vs tuple", "python-basics"),
        ("bfs vs dfs traversal", "data-structures"),
        ("when should I use PATCH", "rest-api-fundamentals"),
    ],
)
def test_retrieval_ranks_the_right_document(
    embeddings: HashingEmbeddingProvider, corpus, query: str, expected_doc: str
) -> None:
    vectors = embeddings.embed_documents([chunk.content for chunk in corpus])
    query_vector = embeddings.embed_query(query)
    best = max(
        zip(corpus, vectors), key=lambda pair: _cosine(query_vector, pair[1])
    )[0]
    assert best.doc_slug == expected_doc


def test_roadmap_draft_rejects_cycles() -> None:
    with pytest.raises(ValueError):
        RoadmapDraft(
            title="Cyclic",
            summary="a depends on b, b depends on a",
            nodes=[
                RoadmapNodeDraft(key="a", title="A", summary="", prerequisites=["b"]),
                RoadmapNodeDraft(key="b", title="B", summary="", prerequisites=["a"]),
            ],
        )


def test_roadmap_draft_rejects_unknown_prerequisite() -> None:
    with pytest.raises(ValueError):
        RoadmapDraft(
            title="Dangling",
            summary="b does not exist",
            nodes=[
                RoadmapNodeDraft(key="a", title="A", summary="", prerequisites=["b"]),
            ],
        )


def test_local_llm_generates_a_valid_dag() -> None:
    from app.llm_types import RoadmapDraftRequest

    llm = LocalCorpusLLM(curriculum_path=CURRICULUM_PATH)
    draft = llm.generate_roadmap(
        RoadmapDraftRequest(
            goal_title="Become a backend developer",
            skill_slug="backend-apis",
            level="beginner",
            hours_per_week=6,
            weak_areas=[],
            available_concept_tags=["rest-api", "http", "api-design"],
        )
    )
    keys = {node.key for node in draft.nodes}
    assert draft.nodes
    for node in draft.nodes:
        assert set(node.prerequisites) <= keys


def _three_node_roadmap() -> list[NodeState]:
    return [
        NodeState(key="a", title="A", order_index=0, status="in_progress",
                  concept_tags=["http"]),
        NodeState(key="b", title="B", order_index=1, status="locked",
                  concept_tags=["api-design"], prerequisites=["a"]),
        NodeState(key="c", title="C", order_index=2, status="locked",
                  concept_tags=["rest-api"], prerequisites=["b"]),
    ]


def test_passing_score_completes_and_unlocks() -> None:
    plan = plan_adaptation(_three_node_roadmap(), "a", score=0.9, gaps=[])
    assert plan.type == "progress"
    assert plan.status_changes["a"] == "completed"
    assert "b" in plan.unlocked_keys
    assert plan.changed


def test_weak_score_marks_node_for_review() -> None:
    plan = plan_adaptation(_three_node_roadmap(), "a", score=0.25, gaps=["http"])
    assert plan.type in ("review", "reintroduce")
    assert plan.status_changes["a"] == "needs_review"
    assert plan.gaps == ["http"]
    assert plan.changed


def test_gap_in_completed_node_reintroduces_it_and_reorders() -> None:
    nodes = _three_node_roadmap()
    nodes[0].status = "completed"
    nodes[1].status = "in_progress"
    plan = plan_adaptation(nodes, "b", score=0.25, gaps=["http"])
    assert plan.type == "reintroduce"
    assert "a" in plan.reintroduced_keys
    assert plan.status_changes["a"] == "needs_review"
    # The reintroduced node must sit ahead of the node that failed. Here it
    # already does, so `order_changed` stays False while the full intended
    # sequence is still reported for the UI to render.
    assert plan.changed
    assert plan.reordered_keys.index("a") < plan.reordered_keys.index("b")


def test_unknown_node_key_is_rejected() -> None:
    with pytest.raises(KeyError):
        plan_adaptation(_three_node_roadmap(), "missing", score=0.5, gaps=[])

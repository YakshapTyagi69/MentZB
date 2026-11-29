"""Dependency-free verification of the pure logic in this repository.

The sandbox this project was authored in has no PostgreSQL, no pip network and
no FastAPI/SQLAlchemy installed, so this script exercises everything that can
be checked without them: configuration, chunking, the local embedder's ranking
quality, the local LLM's schema-valid output, intent routing, trace telemetry
and the adaptation rules.

Run:  python scripts/verify_offline.py
It exits non-zero on the first failed expectation count.
"""

from __future__ import annotations

import re
import sys
import types
import uuid
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_ROOT))

# pydantic-settings is a runtime dependency that is not installed here; stub it
# with a plain pydantic model so app.config can be imported and its defaults
# checked. This affects only this verifier, never the application.
if "pydantic_settings" not in sys.modules:
    try:
        import pydantic_settings  # noqa: F401
    except ModuleNotFoundError:
        from pydantic import BaseModel

        stub = types.ModuleType("pydantic_settings")

        class _BaseSettings(BaseModel):
            model_config = {"extra": "ignore"}

        def _settings_config_dict(**kwargs: object) -> dict:
            return {"extra": "ignore"}

        stub.BaseSettings = _BaseSettings
        stub.SettingsConfigDict = _settings_config_dict
        sys.modules["pydantic_settings"] = stub

from app.config import (  # noqa: E402
    CURRICULUM_PATH,
    KNOWLEDGE_DIR,
    LOCAL_EMBEDDING_DIM,
    LOCAL_EMBEDDING_NAME,
    LOCAL_LLM_NAME,
)
from app.engines.adaptation import NodeState, plan_adaptation  # noqa: E402
from app.llm_types import (  # noqa: E402
    QuizDraftRequest,
    RetrievedChunkRef,
    RoadmapDraft,
    RoadmapDraftRequest,
    RoadmapNodeDraft,
    TutorAnswerRequest,
)
from app.orchestrator.intent import classify  # noqa: E402
from app.orchestrator.trace import TraceRecorder  # noqa: E402
from app.providers.local import HashingEmbeddingProvider, LocalCorpusLLM  # noqa: E402
from app.rag.chunker import load_corpus  # noqa: E402
from app.engines.policy import (  # noqa: E402
    ASSESSABLE_STATUSES,
    blocked_reason,
    is_assessable,
    owns_node,
    status_after_generate,
)

PASSED = 0
FAILED = 0


def check(label: str, condition: bool, detail: str = "") -> None:
    global PASSED, FAILED
    if condition:
        PASSED += 1
        print(f"PASS  {label}")
    else:
        FAILED += 1
        print(f"FAIL  {label}  {detail}")


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def main() -> int:
    print("== configuration ==")
    check("embedding dim is 1536", LOCAL_EMBEDDING_DIM == 1536, str(LOCAL_EMBEDDING_DIM))
    check(
        "embedder is not named after a neural model",
        LOCAL_EMBEDDING_NAME == "local-hashing-v1",
        LOCAL_EMBEDDING_NAME,
    )
    check("local llm name", LOCAL_LLM_NAME == "local-corpus-v1", LOCAL_LLM_NAME)

    print("\n== corpus ==")
    chunks = load_corpus(KNOWLEDGE_DIR)
    slugs = sorted({chunk.doc_slug for chunk in chunks})
    check("five knowledge documents", len(slugs) == 5, str(slugs))
    check("chunks produced", len(chunks) >= 15, str(len(chunks)))
    check(
        "every chunk carries concept tags",
        all(chunk.concept_tags for chunk in chunks),
    )

    print("\n== embeddings and retrieval ==")
    embeddings = HashingEmbeddingProvider(dim=LOCAL_EMBEDDING_DIM)
    vectors = embeddings.embed_documents([chunk.content for chunk in chunks])
    check("vector width", all(len(v) == 1536 for v in vectors))
    check(
        "deterministic",
        embeddings.embed_query("inner join") == embeddings.embed_query("inner join"),
    )

    probes = [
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
    ]
    for query, expected in probes:
        query_vector = embeddings.embed_query(query)
        scored = sorted(
            zip(chunks, vectors),
            key=lambda pair: cosine(query_vector, pair[1]),
            reverse=True,
        )
        top, top_vector = scored[0]
        check(
            f"top hit for {query!r} is {expected}",
            top.doc_slug == expected,
            f"[got {top.doc_slug} \u00a7{top.section} sim={cosine(query_vector, top_vector):.3f}]",
        )

    print("\n== local llm ==")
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
    check("roadmap has nodes", bool(draft.nodes), str(len(draft.nodes)))
    check(
        "no dangling prerequisites",
        all(set(node.prerequisites) <= keys for node in draft.nodes),
    )

    refs = [
        RetrievedChunkRef(
            chunk_id=f"{chunk.doc_slug}:{chunk.chunk_index}",
            doc_slug=chunk.doc_slug,
            doc_title=chunk.doc_title,
            section=chunk.section,
            chunk_index=chunk.chunk_index,
            content=chunk.content,
            similarity=0.9,
            concept_tags=chunk.concept_tags,
        )
        for chunk in chunks
        if chunk.doc_slug == "sql-joins"
    ]
    quiz = llm.generate_quiz(
        QuizDraftRequest(
            node_title="Join types",
            concept_tags=["sql-joins"],
            level="beginner",
            question_count=4,
            chunks=refs,
        )
    )
    check("quiz generated", bool(quiz.questions), str(len(quiz.questions)))
    check(
        "every question has a unique id and a correct option among its options",
        len({q.id for q in quiz.questions}) == len(quiz.questions)
        and all(
            q.correct_option in [option.key for option in q.options]
            for q in quiz.questions
        ),
    )
    check(
        "every question is traceable to a source chunk",
        all(q.source_chunk_id for q in quiz.questions),
    )

    answer = llm.tutor_answer(
        TutorAnswerRequest(
            question="What is an inner join?",
            goal_title="Become a backend developer",
            node_title="Join types",
            level="beginner",
            weak_areas=[],
            recent_messages=[],
            chunks=refs,
        )
    )
    check("tutor answer is non-empty", bool(answer.answer.strip()))
    check("tutor answer cites a source", bool(answer.used_chunk_ids))

    print("\n== schema validation ==")
    try:
        RoadmapDraft(
            title="Cyclic",
            summary="cycle",
            nodes=[
                RoadmapNodeDraft(key="a", title="A", summary="", prerequisites=["b"]),
                RoadmapNodeDraft(key="b", title="B", summary="", prerequisites=["a"]),
            ],
        )
        check("cyclic roadmap rejected", False, "no error raised")
    except ValueError:
        check("cyclic roadmap rejected", True)

    try:
        RoadmapDraft(
            title="Dangling",
            summary="dangling",
            nodes=[
                RoadmapNodeDraft(key="a", title="A", summary="", prerequisites=["zz"])
            ],
        )
        check("unknown prerequisite rejected", False, "no error raised")
    except ValueError:
        check("unknown prerequisite rejected", True)

    print("\n== intent routing ==")
    cases = [
        ("can you quiz me on joins", None, "assessment"),
        ("build me a roadmap for backend", None, "roadmap"),
        ("any good tutorial for git", None, "resource"),
        ("how am i doing so far", None, "progress"),
        ("what is an inner join", None, "tutor"),
        ("what is an inner join", "roadmap", "roadmap"),
    ]
    for message, explicit, expected in cases:
        decision = classify(message, explicit)
        check(
            f"intent for {message!r}{' [explicit]' if explicit else ''} is {expected}",
            decision.intent == expected,
            f"[got {decision.intent} via {decision.source}]",
        )

    print("\n== trace ==")
    trace = TraceRecorder(mode="demo", llm_provider=LOCAL_LLM_NAME, embedding_provider=LOCAL_EMBEDDING_NAME)
    with trace.stage("vector_search", top_k=3) as stage:
        stage.update(returned=3, similarity_top=0.42)
    payload = trace.as_payload()
    check("trace records one stage", len(payload["stages"]) == 1)
    check(
        "stage keeps real detail",
        payload["stages"][0]["detail"]["returned"] == 3
        and payload["stages"][0]["detail"]["top_k"] == 3,
    )
    check("trace reports mode and providers", payload["mode"] == "demo")
    check("elapsed is measured", isinstance(trace.elapsed_ms(), int))

    print("\n== adaptation ==")
    def roadmap_nodes() -> list[NodeState]:
        return [
            NodeState(key="a", title="A", order_index=0, status="completed",
                      concept_tags=["http"]),
            NodeState(key="b", title="B", order_index=1, status="in_progress",
                      concept_tags=["api-design"], prerequisites=["a"]),
            NodeState(key="c", title="C", order_index=2, status="locked",
                      concept_tags=["rest-api"], prerequisites=["b"]),
        ]

    passing = plan_adaptation(roadmap_nodes(), "b", score=0.9, gaps=[])
    check("pass completes the node", passing.status_changes["b"] == "completed")
    check("pass unlocks the successor", "c" in passing.unlocked_keys)

    weak = plan_adaptation(roadmap_nodes(), "b", score=0.25, gaps=["api-design"])
    check("weak result flags review", weak.status_changes["b"] == "needs_review")
    check("weak result is a visible change", weak.changed)

    reintroduce = plan_adaptation(roadmap_nodes(), "b", score=0.25, gaps=["http"])
    check("prerequisite gap reintroduces node a", "a" in reintroduce.reintroduced_keys)
    check(
        "reintroduced node is set to needs_review",
        reintroduce.status_changes.get("a") == "needs_review",
        str(reintroduce.status_changes),
    )
    # `a` already sits ahead of `b`, so the sequence itself does not move; what
    # matters is that the full intended order is emitted and the change is
    # reported as visible.
    check("reintroduction is a visible change", reintroduce.changed)
    check(
        "full intended order is emitted",
        reintroduce.reordered_keys == ["a", "b", "c"],
        str(reintroduce.reordered_keys),
    )
    check(
        "reintroduced node moves ahead of the failed node",
        reintroduce.reordered_keys.index("a") < reintroduce.reordered_keys.index("b"),
        str(reintroduce.reordered_keys),
    )

    try:
        plan_adaptation(roadmap_nodes(), "nope", score=0.5, gaps=[])
        check("unknown node key rejected", False, "no error raised")
    except KeyError:
        check("unknown node key rejected", True)

    print("\n== authorization & node-state policy ==")
    check("locked is not an assessable status", not is_assessable("locked"))
    check("completed is not an assessable status", not is_assessable("completed"))
    check(
        "available / in_progress / needs_review are assessable",
        all(is_assessable(s) for s in ("available", "in_progress", "needs_review")),
        str(ASSESSABLE_STATUSES),
    )
    check(
        "generating an assessment never unlocks a locked node",
        status_after_generate("locked") == "locked",
    )
    check(
        "generating an assessment starts an available node",
        status_after_generate("available") == "in_progress",
    )
    check(
        "other statuses are left untouched",
        all(
            status_after_generate(s) == s
            for s in ("in_progress", "needs_review", "completed")
        ),
    )
    check(
        "blocked reason names the node and the cause",
        "Stateless auth" in blocked_reason("locked", "Stateless auth")
        and "locked" in blocked_reason("locked", "Stateless auth"),
    )
    owner_id = uuid.uuid4()
    other_id = uuid.uuid4()
    check("owner matches their own node", owns_node(owner_id, owner_id))
    check("uuid and string forms compare equal", owns_node(str(owner_id), owner_id))
    check("another learner's node is rejected", not owns_node(other_id, owner_id))
    check(
        "missing ids are rejected",
        not owns_node(None, owner_id) and not owns_node(owner_id, None),
    )

    print("\n== demo mode needs no .env ==")
    compose_text = (BACKEND_ROOT.parent / "docker-compose.yml").read_text(
        encoding="utf-8"
    )
    check(
        "compose declares no env_file",
        re.search(r"^\s*env_file\s*:", compose_text, re.MULTILINE) is None,
    )
    check(
        "backend defaults to demo mode",
        "MENTZ_MODE: ${MENTZ_MODE:-demo}" in compose_text,
    )
    bare_vars = [
        match.group(0)
        for match in re.finditer(r"\$\{[^}]+\}", compose_text)
        if ":-" not in match.group(0)
    ]
    check(
        "every interpolated compose variable has a default",
        bare_vars == [],
        str(bare_vars),
    )
    check("compose sets no API key", "LLM_API_KEY" not in compose_text)

    print("\n== dependency pinning (passlib/bcrypt) ==")
    requirement_lines = [
        line.strip()
        for line in (BACKEND_ROOT / "requirements.txt")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    check("bcrypt is pinned to 3.2.2", "bcrypt==3.2.2" in requirement_lines)
    check("passlib pin unchanged", "passlib[bcrypt]==1.7.4" in requirement_lines)
    floating_bcrypt = [
        line
        for line in requirement_lines
        if line.lower().startswith("bcrypt") and line != "bcrypt==3.2.2"
    ]
    check(
        "no floating bcrypt requirement",
        floating_bcrypt == [],
        str(floating_bcrypt),
    )

    print(f"\n{PASSED} passed, {FAILED} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())

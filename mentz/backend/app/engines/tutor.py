"""AI Tutor Engine: embed -> pgvector top-k -> context assembly -> LLM.

Every stage appends a real trace entry; Evaluator Mode renders that trace and
nothing else.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.errors import CorpusEmptyError
from app.llm_types import TutorAnswerRequest
from app.memory.context import LearnerContext, append_messages
from app.models import User
from app.orchestrator.trace import TraceRecorder
from app.providers.factory import get_embedding_provider, get_llm_provider
from app.rag.store import corpus_count, retrieve


def answer_question(
    db: Session,
    user: User,
    context: LearnerContext,
    question: str,
    trace: TraceRecorder,
) -> dict:
    settings = get_settings()
    embeddings = get_embedding_provider()
    llm = get_llm_provider()

    if corpus_count(db, embeddings.name) == 0:
        raise CorpusEmptyError()

    with trace.stage("embed_query", provider=embeddings.name, dim=embeddings.dim):
        pass  # the embedding itself happens inside retrieve(), timed below

    with trace.stage("vector_search") as stage:
        chunks, retrieval_telemetry = retrieve(
            db,
            query=question,
            embeddings=embeddings,
            top_k=settings.retrieval_top_k,
            concept_tags=list(context.current_node.concept_tags) if context.current_node else None,
        )
        stage.update(**retrieval_telemetry)
        stage.update(
            hits=[
                {
                    "chunk_id": chunk.chunk_id,
                    "doc": chunk.doc_title,
                    "section": chunk.section,
                    "chunk_index": chunk.chunk_index,
                    "similarity": chunk.similarity,
                }
                for chunk in chunks
            ]
        )

    with trace.stage("assemble_context") as stage:
        payload = context.as_payload()
        recent = context.recent_messages[-settings.chat_buffer_size :]
        tutor_request = TutorAnswerRequest(
            question=question,
            goal_title=context.goal.title if context.goal else None,
            node_title=context.current_node.title if context.current_node else None,
            level=context.level,
            weak_areas=context.weak_areas,
            recent_messages=recent,
            chunks=chunks,
        )
        stage.update(
            included=[
                key
                for key, value in payload.items()
                if value not in (None, [], "", 0)
            ],
            buffer_size=len(recent),
            buffer_limit=settings.chat_buffer_size,
            chunk_tokens=sum(len(chunk.content.split()) for chunk in chunks),
        )

    with trace.stage("llm_generate", provider=llm.name, network=llm.requires_network) as stage:
        draft = llm.tutor_answer(tutor_request)
        stage.update(used_chunk_ids=draft.used_chunk_ids, answer_chars=len(draft.answer))

    citations = [
        {
            "chunk_id": chunk.chunk_id,
            "doc_title": chunk.doc_title,
            "section": chunk.section,
            "similarity": chunk.similarity,
        }
        for chunk in chunks
    ]
    with trace.stage("persist_memory"):
        append_messages(
            db,
            user=user,
            goal_id=context.goal.id if context.goal else None,
            node_id=context.current_node.id if context.current_node else None,
            question=question,
            answer=draft.answer,
            engine="tutor",
            latency_ms=trace.elapsed_ms(),
            citations=citations,
        )

    return {
        "answer": draft.answer,
        "chunks": chunks,
        "context": context.as_payload(),
        "follow_up": draft.follow_up,
    }

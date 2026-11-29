"""The orchestrator: one entrypoint, one uniform envelope.

It classifies intent, loads the shared learner context, dispatches to exactly
one engine, and reports which engine ran together with the real trace produced
by that execution.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.config import get_settings
from app.engines import assessment as assessment_engine
from app.engines import resource as resource_engine
from app.engines import roadmap as roadmap_engine
from app.engines import tutor as tutor_engine
from app.memory.context import build_context
from app.models import User
from app.orchestrator.intent import classify
from app.orchestrator.trace import TraceRecorder
from app.providers.factory import get_embedding_provider, get_llm_provider
from app.services.progress import build_progress
from app.services.serialize import serialize_resource


def _roadmap_answer(payload: dict) -> str:
    lines = [payload["title"], payload["summary"], ""]
    lines.extend(
        f"{node['order_index'] + 1}. {node['title']} "
        f"[{node['status']}, ~{node['estimated_hours']:g}h]"
        for node in payload["nodes"]
    )
    return "\n".join(lines)


def _progress_answer(payload: dict) -> str:
    answer = f"You have completed {payload['completion']:.0%} of your active roadmap"
    average = payload["average_score"]
    if average is None:
        answer += " and have not taken an assessment yet."
    else:
        answer += (
            f", averaging {average:.0%} across "
            f"{len(payload['assessments'])} assessment(s)."
        )
    if payload["weak_areas"]:
        answer += f" Current weak areas: {', '.join(payload['weak_areas'])}."
    return answer


def handle_query(
    db: Session,
    user: User,
    message: str,
    intent: str | None = None,
    goal_id: uuid.UUID | None = None,
    current_node_id: uuid.UUID | None = None,
) -> dict:
    settings = get_settings()
    embeddings = get_embedding_provider()
    llm = get_llm_provider()
    trace = TraceRecorder(
        mode=settings.mentz_mode,
        llm_provider=llm.name,
        embedding_provider=embeddings.name,
    )

    with trace.stage("classify_intent", message_chars=len(message)) as stage:
        decision = classify(message, intent)
        stage.update(**decision.as_dict())

    with trace.stage("load_learner_context") as stage:
        context = build_context(
            db,
            user,
            goal_id=goal_id,
            node_id=current_node_id,
            buffer_size=settings.chat_buffer_size,
        )
        stage.update(**context.as_payload())

    answer = ""
    data: dict = {}
    retrieved: list[dict] = []
    adaptation: dict | None = None

    if decision.intent == "tutor":
        result = tutor_engine.answer_question(db, user, context, message, trace)
        answer = result["answer"]
        retrieved = [
            {
                "chunk_id": chunk.chunk_id,
                "doc_slug": chunk.doc_slug,
                "doc_title": chunk.doc_title,
                "section": chunk.section,
                "chunk_index": chunk.chunk_index,
                "content": chunk.content,
                "similarity": chunk.similarity,
                "concept_tags": chunk.concept_tags,
            }
            for chunk in result["chunks"]
        ]
        data = {"follow_up": result["follow_up"]}

    elif decision.intent == "roadmap":
        with trace.stage("roadmap_engine") as stage:
            roadmap, telemetry = roadmap_engine.generate_roadmap(
                db,
                user,
                goal_title=context.goal.title if context.goal else message.strip(),
                skill_slug=context.goal.skill_slug if context.goal else "",
                goal_id=context.goal.id if context.goal else None,
            )
            payload = roadmap_engine.serialize_roadmap(roadmap)
            stage.update(**telemetry)
        data = {"roadmap": payload}
        answer = _roadmap_answer(payload)

    elif decision.intent == "assessment":
        assessment, telemetry = assessment_engine.generate_assessment(
            db, user, context, trace, node_id=current_node_id
        )
        payload = assessment_engine.serialize_assessment(assessment)
        data = {"assessment": payload}
        answer = (
            f"{telemetry['question_count']} question(s) on "
            f"{telemetry['node_title']}, grounded in "
            f"{len(telemetry['grounded_chunk_ids'])} corpus chunk(s). "
            "Submit them to /api/assessments/submit to see the roadmap adapt."
        )

    elif decision.intent == "resource":
        with trace.stage("resource_engine") as stage:
            resources, telemetry = resource_engine.recommend_resources(
                db,
                node_id=context.current_node.id if context.current_node else None,
                concept_tags=(
                    list(context.current_node.concept_tags or [])
                    if context.current_node
                    else None
                ),
                level=context.level,
            )
            stage.update(**telemetry)
        items = [serialize_resource(resource) for resource in resources]
        data = {"resources": items}
        answer = "\n".join(
            f"- {item['title']} ({item['kind']}, {item['level']}) \u2014 {item['url']}"
            for item in items
        ) or "No resources are catalogued for this topic yet."

    else:  # progress
        with trace.stage("progress_lookup") as stage:
            payload = build_progress(db, user, context)
            stage.update(
                completion=payload["completion"],
                node_counts=payload["node_counts"],
                assessments=len(payload["assessments"]),
            )
        data = {"progress": payload}
        answer = _progress_answer(payload)

    return {
        "engine": decision.intent,
        "intent": decision.intent,
        "intent_source": decision.source,
        "answer": answer,
        "data": data,
        "retrieved_chunks": retrieved,
        "context": context.as_payload(),
        "adaptation": adaptation,
        "trace": trace.as_payload(),
        "latency_ms": trace.elapsed_ms(),
    }

"""Assessment Engine: corpus-grounded quizzes, scoring, and visible adaptation.

The quiz is generated from real retrieved chunks, the score is computed here
(never by the model), and a weak result rewrites roadmap rows so the change is
visible in the roadmap UI rather than buried in a log line.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.errors import AssessmentUnavailableError, NotFoundError
from app.engines.adaptation import (
    PASS_THRESHOLD,
    AdaptationPlan,
    NodeState,
    plan_adaptation,
)
from app.engines.policy import (
    blocked_reason,
    is_assessable,
    status_after_generate,
)
from app.llm_types import QuizDraftRequest
from app.memory.context import LearnerContext, record_struggle
from app.models import (
    Assessment,
    AssessmentResult,
    LearnerProfile,
    LearnerSkill,
    Notification,
    RoadmapNode,
    Skill,
    User,
)
from app.orchestrator.trace import TraceRecorder
from app.providers.factory import get_embedding_provider, get_llm_provider
from app.rag.store import retrieve_for_tags
from app.services.authz import get_owned_node

# Exponential moving average: the latest attempt dominates, history still counts.
MASTERY_HISTORY_WEIGHT = 0.6
MASTERY_NEW_WEIGHT = 0.4


def _resolve_node(
    db: Session, user: User, context: LearnerContext, node_id: uuid.UUID | None
) -> RoadmapNode:
    if node_id is not None:
        # Ownership is enforced here, not in the router, so every caller of the
        # engine (including the orchestrator) is covered by the same check.
        return get_owned_node(db, user, node_id)
    if context.current_node is None:
        raise NotFoundError(
            "No roadmap node is active for this learner. "
            "Generate a roadmap before requesting an assessment."
        )
    return context.current_node


def generate_assessment(
    db: Session,
    user: User,
    context: LearnerContext,
    trace: TraceRecorder,
    node_id: uuid.UUID | None = None,
    question_count: int | None = None,
) -> tuple[Assessment, dict]:
    settings = get_settings()
    embeddings = get_embedding_provider()
    llm = get_llm_provider()

    node = _resolve_node(db, user, context, node_id)
    if not is_assessable(node.status):
        raise AssessmentUnavailableError(blocked_reason(node.status, node.title))
    tags = list(node.concept_tags or [])
    count = question_count or settings.default_question_count

    with trace.stage(
        "assessment_retrieval", concept_tags=tags, embedding_model=embeddings.name
    ) as stage:
        chunks = retrieve_for_tags(db, tags, embeddings, limit=max(6, count * 3))
        stage.update(
            chunks_considered=len(chunks),
            chunk_ids=[chunk.chunk_id for chunk in chunks],
            docs=sorted({chunk.doc_slug for chunk in chunks}),
        )

    if not chunks:
        raise AssessmentUnavailableError(
            f"The knowledge corpus has no embedded material for '{node.title}', "
            "so a grounded quiz cannot be generated. Run: python -m app.seed --reembed"
        )

    with trace.stage(
        "assessment_generate", provider=llm.name, network=llm.requires_network
    ) as stage:
        draft = llm.generate_quiz(
            QuizDraftRequest(
                node_title=node.title,
                concept_tags=tags,
                level=context.level,
                question_count=count,
                chunks=chunks,
            )
        )
        stage.update(
            questions=len(draft.questions),
            schema_validated=True,
            source_chunk_ids=[q.source_chunk_id for q in draft.questions],
        )

    if not draft.questions:
        raise AssessmentUnavailableError(
            f"No gradeable questions could be grounded in the corpus for "
            f"'{node.title}'."
        )

    assessment = Assessment(
        user_id=user.id,
        node_id=node.id,
        kind="milestone",
        questions=[question.model_dump() for question in draft.questions],
        generated_by=llm.name,
        grounded_chunk_ids=[chunk.chunk_id for chunk in chunks],
    )
    db.add(assessment)

    started = status_after_generate(node.status)
    if started != node.status:
        node.status = started
        db.add(node)

    db.commit()
    db.refresh(assessment)

    telemetry = {
        "assessment_id": str(assessment.id),
        "node_id": str(node.id),
        "node_title": node.title,
        "concept_tags": tags,
        "question_count": len(draft.questions),
        "generated_by": llm.name,
        "grounded_chunk_ids": assessment.grounded_chunk_ids,
    }
    return assessment, telemetry


def serialize_assessment(assessment: Assessment) -> dict:
    """Client-facing view: the answer key is deliberately withheld."""
    return {
        "id": str(assessment.id),
        "node_id": str(assessment.node_id) if assessment.node_id else None,
        "kind": assessment.kind,
        "generated_by": assessment.generated_by,
        "question_count": len(assessment.questions or []),
        "grounded_chunk_ids": list(assessment.grounded_chunk_ids or []),
        "questions": [
            {
                "index": index,
                "id": question["id"],
                "prompt": question["prompt"],
                "options": question["options"],
                "concept_tag": question["concept_tag"],
                "source_chunk_id": question.get("source_chunk_id"),
                "source_doc": question.get("source_doc"),
            }
            for index, question in enumerate(assessment.questions or [])
        ],
    }


def _node_states(nodes: list[RoadmapNode]) -> list[NodeState]:
    return [
        NodeState(
            key=node.key,
            title=node.title,
            order_index=node.order_index,
            status=node.status,
            concept_tags=list(node.concept_tags or []),
            prerequisites=list(node.prerequisites or []),
            review_count=node.review_count,
        )
        for node in nodes
    ]


def _apply_plan(
    db: Session, nodes: list[RoadmapNode], plan: AdaptationPlan, score: float
) -> dict:
    by_key = {node.key: node for node in nodes}

    for key, status in plan.status_changes.items():
        node = by_key.get(key)
        if node is None:
            continue
        node.status = status
        if status == "needs_review":
            node.review_count += 1
        if key == plan.target_key:
            node.mastery = round(score, 4)
        node.last_adaptation = {
            "type": plan.type,
            "reason": plan.reason,
            "score": plan.score,
            "at": datetime.now(tz=timezone.utc).isoformat(),
        }
        db.add(node)

    if plan.order_changed and plan.reordered_keys:
        for position, key in enumerate(plan.reordered_keys):
            node = by_key.get(key)
            if node is not None:
                node.order_index = position
                db.add(node)

    db.commit()
    return {
        "applied_status_changes": plan.status_changes,
        "applied_order": plan.reordered_keys if plan.order_changed else [],
    }


def _update_skill_mastery(
    db: Session, profile: LearnerProfile, skill_slug: str | None, score: float
) -> dict | None:
    if not skill_slug:
        return None
    skill = db.execute(
        select(Skill).where(Skill.slug == skill_slug)
    ).scalar_one_or_none()
    if skill is None:
        return None

    learner_skill = db.execute(
        select(LearnerSkill).where(
            LearnerSkill.profile_id == profile.id, LearnerSkill.skill_id == skill.id
        )
    ).scalar_one_or_none()

    if learner_skill is None:
        learner_skill = LearnerSkill(
            profile_id=profile.id,
            skill_id=skill.id,
            mastery=round(score, 4),
            assessments_taken=1,
            last_assessed_at=datetime.now(tz=timezone.utc),
        )
    else:
        blended = (
            learner_skill.mastery * MASTERY_HISTORY_WEIGHT + score * MASTERY_NEW_WEIGHT
        )
        learner_skill.mastery = round(blended, 4)
        learner_skill.assessments_taken += 1
        learner_skill.last_assessed_at = datetime.now(tz=timezone.utc)

    db.add(learner_skill)
    db.commit()
    db.refresh(learner_skill)
    return {
        "skill": skill.name,
        "slug": skill.slug,
        "mastery": learner_skill.mastery,
        "assessments_taken": learner_skill.assessments_taken,
    }


def submit_assessment(
    db: Session,
    user: User,
    context: LearnerContext,
    trace: TraceRecorder,
    assessment_id: uuid.UUID,
    answers: list[dict],
) -> tuple[AssessmentResult, dict]:
    assessment = db.execute(
        select(Assessment).where(
            Assessment.id == assessment_id, Assessment.user_id == user.id
        )
    ).scalar_one_or_none()
    if assessment is None:
        raise NotFoundError(f"Assessment {assessment_id} not found for this learner")

    questions = list(assessment.questions or [])
    by_id = {str(answer.get("question_id")): str(answer.get("selected_option")) for answer in answers}

    graded: list[dict] = []
    gaps: list[str] = []
    passed_tags: list[str] = []
    correct = 0

    with trace.stage("score_submission", submitted=len(answers)) as stage:
        for index, question in enumerate(questions):
            selected = by_id.get(str(question["id"]))
            is_correct = selected == question["correct_option"]
            if is_correct:
                correct += 1
                if question["concept_tag"] not in passed_tags:
                    passed_tags.append(question["concept_tag"])
            elif question["concept_tag"] not in gaps:
                gaps.append(question["concept_tag"])

            graded.append(
                {
                    "index": index,
                    "question_id": question["id"],
                    "prompt": question["prompt"],
                    "selected_option": selected,
                    "correct_option": question["correct_option"],
                    "is_correct": is_correct,
                    "concept_tag": question["concept_tag"],
                    "explanation": question.get("explanation", ""),
                    "source_chunk_id": question.get("source_chunk_id"),
                }
            )

        total = len(questions)
        score = round(correct / total, 4) if total else 0.0
        # A tag counts as a strength only if nothing tagged with it was missed.
        passed_tags = [tag for tag in passed_tags if tag not in gaps]
        stage.update(score=score, correct=correct, total=total, gaps=gaps)

    node = db.get(RoadmapNode, assessment.node_id) if assessment.node_id else None
    adaptation: dict | None = None

    if node is not None:
        with trace.stage("adapt_roadmap", threshold=PASS_THRESHOLD) as stage:
            siblings = sorted(node.roadmap.nodes, key=lambda n: n.order_index)
            plan = plan_adaptation(_node_states(siblings), node.key, score, gaps)
            applied = _apply_plan(db, siblings, plan, score)
            adaptation = {
                "type": plan.type,
                "reason": plan.reason,
                "score": plan.score,
                "target_node_id": str(node.id),
                "target_node_key": plan.target_key,
                "status_changes": plan.status_changes,
                "reordered_keys": plan.reordered_keys,
                "order_changed": plan.order_changed,
                "reintroduced_keys": plan.reintroduced_keys,
                "unlocked_keys": plan.unlocked_keys,
                "gaps": plan.gaps,
                "threshold": PASS_THRESHOLD,
                "applied": applied,
            }
            stage.update(**{k: v for k, v in adaptation.items() if k != "applied"})

    result = AssessmentResult(
        assessment_id=assessment.id,
        user_id=user.id,
        score=score,
        correct_count=correct,
        total_count=total,
        answers=graded,
        gaps=gaps,
        adaptation=adaptation,
    )
    db.add(result)
    db.commit()
    db.refresh(result)

    with trace.stage("persist_memory") as stage:
        profile = record_struggle(
            db,
            user=user,
            concept_tags=gaps if gaps else passed_tags,
            score=score,
            node_title=node.title if node else "unscoped",
        )
        mastery = _update_skill_mastery(
            db,
            profile,
            context.goal.skill_slug if context.goal else None,
            score,
        )
        stage.update(
            weak_areas=list(profile.weak_areas or []),
            strengths=list(profile.strengths or []),
            skill_mastery=mastery,
        )

    if adaptation is not None and adaptation["type"] != "progress":
        db.add(
            Notification(
                user_id=user.id,
                kind="adaptation",
                title="Your roadmap was adjusted",
                body=adaptation["reason"],
                payload={
                    "type": adaptation["type"],
                    "status_changes": adaptation["status_changes"],
                    "reintroduced_keys": adaptation["reintroduced_keys"],
                },
            )
        )
        db.commit()

    telemetry = {
        "assessment_id": str(assessment.id),
        "result_id": str(result.id),
        "score": score,
        "correct": correct,
        "total": total,
        "gaps": gaps,
        "strengths_confirmed": passed_tags,
        "skill_mastery": mastery,
        "adaptation": adaptation,
    }
    return result, telemetry


def serialize_result(result: AssessmentResult) -> dict:
    return {
        "id": str(result.id),
        "assessment_id": str(result.assessment_id),
        "score": result.score,
        "correct_count": result.correct_count,
        "total_count": result.total_count,
        "passed": result.score >= PASS_THRESHOLD,
        "gaps": list(result.gaps or []),
        "answers": list(result.answers or []),
        "adaptation": result.adaptation,
    }

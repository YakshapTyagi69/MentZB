"""Assessment generation and grading (grading drives roadmap adaptation)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import current_user, get_db
from app.config import get_settings
from app.engines.assessment import (
    generate_assessment,
    serialize_assessment,
    serialize_result,
    submit_assessment,
)
from app.engines.roadmap import serialize_roadmap
from app.memory.context import build_context
from app.models import User
from app.orchestrator.trace import TraceRecorder
from app.providers.factory import get_embedding_provider, get_llm_provider
from app.schemas import (
    AssessmentGenerateRequest,
    AssessmentResponse,
    AssessmentResultResponse,
    AssessmentSubmitRequest,
)

router = APIRouter(prefix="/api/assessments", tags=["assessments"])


def _recorder() -> TraceRecorder:
    settings = get_settings()
    return TraceRecorder(
        mode=settings.mentz_mode,
        llm_provider=get_llm_provider().name,
        embedding_provider=get_embedding_provider().name,
    )


@router.post("/generate", response_model=AssessmentResponse, status_code=201)
def generate(
    payload: AssessmentGenerateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> AssessmentResponse:
    trace = _recorder()
    context = build_context(db, user, node_id=payload.node_id)
    assessment, telemetry = generate_assessment(
        db,
        user,
        context,
        trace,
        node_id=payload.node_id,
        question_count=payload.question_count,
    )
    telemetry["trace"] = trace.as_payload()
    return AssessmentResponse(
        assessment=serialize_assessment(assessment), telemetry=telemetry
    )


@router.post("/submit", response_model=AssessmentResultResponse)
def submit(
    payload: AssessmentSubmitRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> AssessmentResultResponse:
    trace = _recorder()
    context = build_context(db, user)
    result, telemetry = submit_assessment(
        db,
        user,
        context,
        trace,
        assessment_id=payload.assessment_id,
        answers=[answer.model_dump() for answer in payload.answers],
    )
    telemetry["trace"] = trace.as_payload()

    refreshed = build_context(db, user)
    roadmap_payload = (
        serialize_roadmap(refreshed.roadmap) if refreshed.roadmap is not None else None
    )
    return AssessmentResultResponse(
        result=serialize_result(result),
        adaptation=result.adaptation,
        roadmap=roadmap_payload,
        telemetry=telemetry,
    )

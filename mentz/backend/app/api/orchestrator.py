"""The single orchestrator entrypoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import current_user, get_db
from app.models import User
from app.orchestrator.service import handle_query
from app.schemas import OrchestratorQueryRequest, OrchestratorResponse

router = APIRouter(prefix="/api/orchestrator", tags=["orchestrator"])


@router.post("/query", response_model=OrchestratorResponse)
def query(
    payload: OrchestratorQueryRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> OrchestratorResponse:
    result = handle_query(
        db,
        user,
        message=payload.message,
        intent=payload.intent,
        goal_id=payload.goal_id,
        current_node_id=payload.current_node_id,
    )
    return OrchestratorResponse(**result)

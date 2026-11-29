"""Resource recommendations for a roadmap node or a set of concept tags."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import current_user, get_db
from app.engines.resource import recommend_resources
from app.memory.context import build_context
from app.models import User
from app.schemas import ResourceRecommendRequest, ResourceResponse
from app.services.authz import get_owned_node
from app.services.serialize import serialize_resource

router = APIRouter(prefix="/api/resources", tags=["resources"])


@router.post("/recommend", response_model=ResourceResponse)
def recommend(
    payload: ResourceRecommendRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> ResourceResponse:
    if payload.node_id is not None:
        # Reject another learner's node id before it reaches the engine.
        get_owned_node(db, user, payload.node_id)
    context = build_context(db, user, node_id=payload.node_id)
    tags = payload.concept_tags or (
        list(context.current_node.concept_tags or []) if context.current_node else None
    )
    resources, telemetry = recommend_resources(
        db,
        concept_tags=tags,
        node_id=payload.node_id,
        level=context.level,
        limit=payload.limit,
    )
    return ResourceResponse(
        resources=[serialize_resource(resource) for resource in resources],
        telemetry=telemetry,
    )

"""Roadmap generation and retrieval."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import current_user, get_db
from app.engines.roadmap import generate_roadmap, get_roadmap, serialize_roadmap
from app.models import User
from app.schemas import RoadmapGenerateRequest, RoadmapResponse

router = APIRouter(prefix="/api/roadmaps", tags=["roadmaps"])


@router.post("/generate", response_model=RoadmapResponse, status_code=201)
def generate(
    payload: RoadmapGenerateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> RoadmapResponse:
    roadmap, telemetry = generate_roadmap(
        db,
        user,
        goal_title=payload.goal_title,
        skill_slug=payload.skill_slug,
        level=payload.level,
        hours_per_week=payload.hours_per_week,
        goal_id=payload.goal_id,
    )
    return RoadmapResponse(roadmap=serialize_roadmap(roadmap), telemetry=telemetry)


@router.get("/{roadmap_id}", response_model=RoadmapResponse)
def read(
    roadmap_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> RoadmapResponse:
    roadmap = get_roadmap(db, user, roadmap_id)
    return RoadmapResponse(
        roadmap=serialize_roadmap(roadmap),
        telemetry={"generated_by": roadmap.generated_by, "version": roadmap.version},
    )

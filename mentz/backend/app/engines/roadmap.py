"""Roadmap Engine: goal -> Pydantic-validated DAG persisted as rows."""

from __future__ import annotations

import uuid

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.llm_types import RoadmapDraftRequest
from app.memory.context import get_or_create_profile
from app.models import Goal, Roadmap, RoadmapNode, Skill, User
from app.providers.factory import get_llm_provider


def _available_concept_tags(db: Session) -> list[str]:
    tags: set[str] = set()
    for skill in db.execute(select(Skill)).scalars().all():
        tags.update(skill.concept_tags or [])
    return sorted(tags)


def generate_roadmap(
    db: Session,
    user: User,
    goal_title: str,
    skill_slug: str,
    level: str | None = None,
    hours_per_week: int | None = None,
    goal_id: uuid.UUID | None = None,
) -> tuple[Roadmap, dict]:
    profile = get_or_create_profile(db, user)
    resolved_level = level or profile.level
    resolved_hours = hours_per_week or profile.hours_per_week

    if goal_id is not None:
        goal = db.execute(
            select(Goal).where(Goal.id == goal_id, Goal.user_id == user.id)
        ).scalar_one_or_none()
        if goal is None:
            raise NotFoundError(f"Goal {goal_id} not found")
    else:
        goal = Goal(
            user_id=user.id,
            title=goal_title,
            skill_slug=skill_slug,
            level=resolved_level,
            hours_per_week=resolved_hours,
        )
        db.add(goal)
        db.flush()

    llm = get_llm_provider()
    draft = llm.generate_roadmap(
        RoadmapDraftRequest(
            goal_title=goal.title,
            skill_slug=goal.skill_slug,
            level=resolved_level,
            hours_per_week=resolved_hours,
            weak_areas=list(profile.weak_areas or []),
            available_concept_tags=_available_concept_tags(db),
        )
    )

    previous = db.execute(
        select(Roadmap).where(Roadmap.goal_id == goal.id).order_by(desc(Roadmap.version))
    ).scalars().first()
    version = (previous.version + 1) if previous else 1

    roadmap = Roadmap(
        goal_id=goal.id,
        title=draft.title,
        summary=draft.summary,
        generated_by=llm.name,
        version=version,
    )
    db.add(roadmap)
    db.flush()

    for index, node in enumerate(draft.nodes):
        db.add(
            RoadmapNode(
                roadmap_id=roadmap.id,
                key=node.key,
                title=node.title,
                summary=node.summary,
                order_index=index,
                status="available" if not node.prerequisites else "locked",
                prerequisites=node.prerequisites,
                concept_tags=node.concept_tags,
                estimated_hours=node.estimated_hours,
            )
        )

    profile.active_goal_id = goal.id
    profile.level = resolved_level
    profile.hours_per_week = resolved_hours
    db.add(profile)
    db.commit()
    db.refresh(roadmap)

    telemetry = {
        "generated_by": llm.name,
        "node_count": len(draft.nodes),
        "version": version,
        "schema_validated": True,
        "weak_areas_considered": list(profile.weak_areas or []),
    }
    return roadmap, telemetry


def serialize_roadmap(roadmap: Roadmap) -> dict:
    """One shape for every roadmap payload the API returns."""
    nodes = sorted(roadmap.nodes, key=lambda n: n.order_index)
    completed = [node for node in nodes if node.status == "completed"]
    return {
        "id": str(roadmap.id),
        "goal_id": str(roadmap.goal_id),
        "title": roadmap.title,
        "summary": roadmap.summary,
        "version": roadmap.version,
        "generated_by": roadmap.generated_by,
        "completion": round(len(completed) / len(nodes), 4) if nodes else 0.0,
        "nodes": [
            {
                "id": str(node.id),
                "key": node.key,
                "title": node.title,
                "summary": node.summary,
                "order_index": node.order_index,
                "status": node.status,
                "concept_tags": list(node.concept_tags or []),
                "prerequisites": list(node.prerequisites or []),
                "estimated_hours": node.estimated_hours,
                "mastery": node.mastery,
                "review_count": node.review_count,
                "last_adaptation": node.last_adaptation,
            }
            for node in nodes
        ],
    }


def get_roadmap(db: Session, user: User, roadmap_id: uuid.UUID) -> Roadmap:
    roadmap = db.execute(
        select(Roadmap)
        .join(Goal, Goal.id == Roadmap.goal_id)
        .where(Roadmap.id == roadmap_id, Goal.user_id == user.id)
    ).scalar_one_or_none()
    if roadmap is None:
        raise NotFoundError(f"Roadmap {roadmap_id} not found")
    return roadmap

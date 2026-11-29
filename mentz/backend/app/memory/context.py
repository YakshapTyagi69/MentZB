"""Learner Context & Memory layer.

Every engine reads context from here and writes outcomes back through here, so
there is exactly one definition of "what MentZ knows about this learner".
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.models import (
    AIConversation,
    AIMessage,
    Goal,
    LearnerProfile,
    Roadmap,
    RoadmapNode,
    User,
)


@dataclass
class LearnerContext:
    user_id: uuid.UUID
    level: str
    hours_per_week: int
    weak_areas: list[str]
    strengths: list[str]
    struggle_history: list[dict]
    goal: Goal | None = None
    roadmap: Roadmap | None = None
    current_node: RoadmapNode | None = None
    completed_node_titles: list[str] = field(default_factory=list)
    recent_messages: list[dict] = field(default_factory=list)

    def as_payload(self) -> dict:
        """Exactly the context elements handed to the model, for the UI to show."""
        return {
            "goal": self.goal.title if self.goal else None,
            "goal_id": str(self.goal.id) if self.goal else None,
            "level": self.level,
            "hours_per_week": self.hours_per_week,
            "current_node": self.current_node.title if self.current_node else None,
            "current_node_id": str(self.current_node.id) if self.current_node else None,
            "completed_prerequisites": self.completed_node_titles,
            "weak_areas": self.weak_areas,
            "strengths": self.strengths,
            "struggle_history": self.struggle_history[-5:],
            "recent_message_count": len(self.recent_messages),
        }


def get_or_create_profile(db: Session, user: User) -> LearnerProfile:
    profile = db.execute(
        select(LearnerProfile).where(LearnerProfile.user_id == user.id)
    ).scalar_one_or_none()
    if profile is None:
        profile = LearnerProfile(user_id=user.id)
        db.add(profile)
        db.commit()
        db.refresh(profile)
    return profile


def _resolve_goal(db: Session, user: User, profile: LearnerProfile, goal_id: uuid.UUID | None) -> Goal | None:
    if goal_id is not None:
        return db.execute(
            select(Goal).where(Goal.id == goal_id, Goal.user_id == user.id)
        ).scalar_one_or_none()
    if profile.active_goal_id:
        goal = db.get(Goal, profile.active_goal_id)
        if goal is not None and goal.user_id == user.id:
            return goal
    return db.execute(
        select(Goal)
        .where(Goal.user_id == user.id, Goal.status == "active")
        .order_by(desc(Goal.created_at))
    ).scalars().first()


def _resolve_current_node(
    roadmap: Roadmap | None, node_id: uuid.UUID | None
) -> RoadmapNode | None:
    if roadmap is None:
        return None
    if node_id is not None:
        for node in roadmap.nodes:
            if node.id == node_id:
                return node
    for status in ("in_progress", "needs_review", "available"):
        for node in roadmap.nodes:
            if node.status == status:
                return node
    return roadmap.nodes[0] if roadmap.nodes else None


def build_context(
    db: Session,
    user: User,
    goal_id: uuid.UUID | None = None,
    node_id: uuid.UUID | None = None,
    buffer_size: int = 6,
) -> LearnerContext:
    profile = get_or_create_profile(db, user)
    goal = _resolve_goal(db, user, profile, goal_id)

    roadmap = None
    if goal is not None:
        roadmap = db.execute(
            select(Roadmap)
            .where(Roadmap.goal_id == goal.id)
            .order_by(desc(Roadmap.version))
        ).scalars().first()

    current_node = _resolve_current_node(roadmap, node_id)
    completed = (
        [node.title for node in roadmap.nodes if node.status == "completed"]
        if roadmap
        else []
    )

    recent_messages: list[dict] = []
    if goal is not None:
        conversation = db.execute(
            select(AIConversation)
            .where(AIConversation.user_id == user.id, AIConversation.goal_id == goal.id)
            .order_by(desc(AIConversation.created_at))
        ).scalars().first()
        if conversation is not None:
            rows = db.execute(
                select(AIMessage)
                .where(AIMessage.conversation_id == conversation.id)
                .order_by(desc(AIMessage.created_at))
                .limit(buffer_size)
            ).scalars().all()
            recent_messages = [
                {"role": row.role, "content": row.content} for row in reversed(rows)
            ]

    return LearnerContext(
        user_id=user.id,
        level=profile.level,
        hours_per_week=profile.hours_per_week,
        weak_areas=list(profile.weak_areas or []),
        strengths=list(profile.strengths or []),
        struggle_history=list(profile.struggle_history or []),
        goal=goal,
        roadmap=roadmap,
        current_node=current_node,
        completed_node_titles=completed,
        recent_messages=recent_messages,
    )


def record_struggle(
    db: Session, user: User, concept_tags: list[str], score: float, node_title: str
) -> LearnerProfile:
    profile = get_or_create_profile(db, user)
    weak = set(profile.weak_areas or [])
    strong = set(profile.strengths or [])
    if score < 0.6:
        weak.update(concept_tags)
        strong.difference_update(concept_tags)
    else:
        strong.update(concept_tags)
        weak.difference_update(concept_tags)
    history = list(profile.struggle_history or [])
    history.append(
        {
            "node": node_title,
            "concept_tags": concept_tags,
            "score": round(score, 3),
            "at": datetime.now(tz=timezone.utc).isoformat(),
        }
    )
    profile.weak_areas = sorted(weak)
    profile.strengths = sorted(strong)
    profile.struggle_history = history[-50:]
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile


def append_messages(
    db: Session,
    user: User,
    goal_id: uuid.UUID | None,
    node_id: uuid.UUID | None,
    question: str,
    answer: str,
    engine: str,
    latency_ms: int,
    citations: list[dict],
) -> AIConversation:
    conversation = None
    if goal_id is not None:
        conversation = db.execute(
            select(AIConversation)
            .where(AIConversation.user_id == user.id, AIConversation.goal_id == goal_id)
            .order_by(desc(AIConversation.created_at))
        ).scalars().first()
    if conversation is None:
        conversation = AIConversation(user_id=user.id, goal_id=goal_id, node_id=node_id)
        db.add(conversation)
        db.flush()

    db.add(AIMessage(conversation_id=conversation.id, role="user", content=question))
    db.add(
        AIMessage(
            conversation_id=conversation.id,
            role="assistant",
            content=answer,
            engine=engine,
            latency_ms=latency_ms,
            citations=citations,
        )
    )
    db.commit()
    return conversation

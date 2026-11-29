"""Progress aggregation shared by the orchestrator and GET /api/progress."""

from __future__ import annotations

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.memory.context import LearnerContext, get_or_create_profile
from app.models import (
    Assessment,
    AssessmentResult,
    LearnerSkill,
    Notification,
    Skill,
    User,
)

NODE_STATUSES = ("locked", "available", "in_progress", "needs_review", "completed")


def build_progress(db: Session, user: User, context: LearnerContext) -> dict:
    profile = get_or_create_profile(db, user)

    node_counts = {status: 0 for status in NODE_STATUSES}
    completion = 0.0
    roadmap_payload = None

    if context.roadmap is not None:
        nodes = sorted(context.roadmap.nodes, key=lambda n: n.order_index)
        for node in nodes:
            node_counts[node.status] = node_counts.get(node.status, 0) + 1
        if nodes:
            completion = round(node_counts.get("completed", 0) / len(nodes), 4)
        roadmap_payload = {
            "id": str(context.roadmap.id),
            "title": context.roadmap.title,
            "version": context.roadmap.version,
            "node_count": len(nodes),
            "current_node": (
                {
                    "id": str(context.current_node.id),
                    "key": context.current_node.key,
                    "title": context.current_node.title,
                    "status": context.current_node.status,
                }
                if context.current_node
                else None
            ),
        }

    skill_rows = db.execute(
        select(LearnerSkill, Skill)
        .join(Skill, Skill.id == LearnerSkill.skill_id)
        .where(LearnerSkill.profile_id == profile.id)
        .order_by(Skill.name)
    ).all()
    skills = [
        {
            "skill": skill.name,
            "slug": skill.slug,
            "mastery": learner_skill.mastery,
            "assessments_taken": learner_skill.assessments_taken,
            "last_assessed_at": (
                learner_skill.last_assessed_at.isoformat()
                if learner_skill.last_assessed_at
                else None
            ),
        }
        for learner_skill, skill in skill_rows
    ]

    result_rows = db.execute(
        select(AssessmentResult, Assessment)
        .join(Assessment, Assessment.id == AssessmentResult.assessment_id)
        .where(AssessmentResult.user_id == user.id)
        .order_by(desc(AssessmentResult.created_at))
        .limit(10)
    ).all()
    assessments = [
        {
            "result_id": str(result.id),
            "assessment_id": str(assessment.id),
            "node_id": str(assessment.node_id) if assessment.node_id else None,
            "score": result.score,
            "correct_count": result.correct_count,
            "total_count": result.total_count,
            "gaps": list(result.gaps or []),
            "adaptation_type": (result.adaptation or {}).get("type"),
            "taken_at": result.created_at.isoformat() if result.created_at else None,
        }
        for result, assessment in result_rows
    ]
    average_score = (
        round(sum(item["score"] for item in assessments) / len(assessments), 4)
        if assessments
        else None
    )

    notifications = [
        {
            "id": str(notification.id),
            "kind": notification.kind,
            "title": notification.title,
            "body": notification.body,
            "payload": notification.payload,
            "read": notification.read_at is not None,
            "created_at": (
                notification.created_at.isoformat() if notification.created_at else None
            ),
        }
        for notification in db.execute(
            select(Notification)
            .where(Notification.user_id == user.id)
            .order_by(desc(Notification.created_at))
            .limit(10)
        ).scalars().all()
    ]

    return {
        "goal": (
            {
                "id": str(context.goal.id),
                "title": context.goal.title,
                "skill_slug": context.goal.skill_slug,
            }
            if context.goal
            else None
        ),
        "roadmap": roadmap_payload,
        "node_counts": node_counts,
        "completion": completion,
        "skills": skills,
        "assessments": assessments,
        "average_score": average_score,
        "weak_areas": list(profile.weak_areas or []),
        "strengths": list(profile.strengths or []),
        "struggle_history": list(profile.struggle_history or [])[-5:],
        "notifications": notifications,
    }

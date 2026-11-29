"""Shared row serializers used by more than one engine or router."""

from __future__ import annotations

from app.models import LearnerProfile, Resource


def serialize_resource(resource: Resource) -> dict:
    return {
        "id": str(resource.id),
        "concept_tag": resource.concept_tag,
        "title": resource.title,
        "url": resource.url,
        "kind": resource.kind,
        "level": resource.level,
        "source": resource.source,
        "description": resource.description,
        "lookup_count": resource.lookup_count,
    }


def serialize_profile(profile: LearnerProfile) -> dict:
    return {
        "id": str(profile.id),
        "level": profile.level,
        "hours_per_week": profile.hours_per_week,
        "weak_areas": list(profile.weak_areas or []),
        "strengths": list(profile.strengths or []),
        "active_goal_id": (
            str(profile.active_goal_id) if profile.active_goal_id else None
        ),
    }

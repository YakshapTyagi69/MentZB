"""Ownership checks for rows addressed by UUID.

Roadmap nodes are reachable only through the authenticated learner's goals, so
supplying another learner's node id is rejected instead of silently honoured.
The rules themselves are pure and live in `app/engines/policy.py`; this module
is the database lookup that applies them.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AuthorizationError, NotFoundError
from app.engines.policy import owns_node
from app.models import Goal, Roadmap, RoadmapNode, User


def get_owned_node(db: Session, user: User, node_id: uuid.UUID) -> RoadmapNode:
    """Return the node only if it belongs to this learner's roadmap/goal."""
    row = db.execute(
        select(RoadmapNode, Goal.user_id)
        .join(Roadmap, Roadmap.id == RoadmapNode.roadmap_id)
        .join(Goal, Goal.id == Roadmap.goal_id)
        .where(RoadmapNode.id == node_id)
    ).one_or_none()

    if row is None:
        raise NotFoundError(f"Roadmap node {node_id} not found")

    node, owner_id = row
    if not owns_node(owner_id, user.id):
        raise AuthorizationError(
            f"Roadmap node {node_id} belongs to a different learner"
        )
    return node

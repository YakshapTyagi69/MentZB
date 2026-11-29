"""Pure authorization and node-state policy.

Deliberately dependency-free (no SQLAlchemy, no FastAPI, no pydantic) so the
rules that protect learner data can be unit-tested without a database. The
database-backed lookup that uses these rules lives in `app/services/authz.py`.
"""

from __future__ import annotations

# A milestone assessment is only meaningful for work the learner has actually
# reached. "locked" means the prerequisites are unmet and "completed" means the
# node was already passed; neither may be assessed, and neither may be silently
# promoted to "in_progress" by calling an assessment endpoint.
ASSESSABLE_STATUSES = ("available", "in_progress", "needs_review")

BLOCKED_REASONS = {
    "locked": (
        "its prerequisites are not complete yet, so it is still locked. "
        "Finish the earlier nodes first."
    ),
    "completed": (
        "it is already completed. Reset it or pick the next node to assess again."
    ),
}


def owns_node(node_owner_id: object, user_id: object) -> bool:
    """True only when the node's goal belongs to the authenticated learner."""
    if node_owner_id is None or user_id is None:
        return False
    return str(node_owner_id) == str(user_id)


def is_assessable(status: str) -> bool:
    return status in ASSESSABLE_STATUSES


def blocked_reason(status: str, node_title: str) -> str:
    detail = BLOCKED_REASONS.get(
        status, f"its status is '{status}', which cannot be assessed."
    )
    return f"'{node_title}' cannot be assessed because {detail}"


def status_after_generate(status: str) -> str:
    """Generating a quiz starts an available node; it never unlocks anything."""
    return "in_progress" if status == "available" else status

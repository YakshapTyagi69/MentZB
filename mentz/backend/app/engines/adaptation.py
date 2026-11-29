"""Pure adaptation logic: quiz outcome -> roadmap change.

Kept free of SQLAlchemy on purpose so the rule that matters most for the viva
("a weak result visibly changes the roadmap") is unit-testable on its own.
"""

from __future__ import annotations

from dataclasses import dataclass, field

PASS_THRESHOLD = 0.6


@dataclass
class NodeState:
    key: str
    title: str
    order_index: int
    status: str
    concept_tags: list[str] = field(default_factory=list)
    prerequisites: list[str] = field(default_factory=list)
    review_count: int = 0


@dataclass
class AdaptationPlan:
    type: str  # "progress" | "review" | "reintroduce"
    reason: str
    score: float
    target_key: str
    gaps: list[str] = field(default_factory=list)
    status_changes: dict[str, str] = field(default_factory=dict)
    reordered_keys: list[str] = field(default_factory=list)
    # True only when reordered_keys differs from the roadmap's current order.
    # reordered_keys itself is always the full intended sequence when nodes are
    # reintroduced, so the UI can render the sequence even for a no-move plan.
    order_changed: bool = False
    reintroduced_keys: list[str] = field(default_factory=list)
    unlocked_keys: list[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return bool(
            self.status_changes or self.order_changed or self.reintroduced_keys
        )


def _unlockable(nodes: list[NodeState], completed: set[str]) -> list[str]:
    unlocked = []
    for node in nodes:
        if node.status != "locked":
            continue
        if all(prereq in completed for prereq in node.prerequisites):
            unlocked.append(node.key)
    return unlocked


def plan_adaptation(
    nodes: list[NodeState],
    target_key: str,
    score: float,
    gaps: list[str],
    pass_threshold: float = PASS_THRESHOLD,
) -> AdaptationPlan:
    ordered = sorted(nodes, key=lambda n: n.order_index)
    by_key = {node.key: node for node in ordered}
    if target_key not in by_key:
        raise KeyError(f"unknown roadmap node '{target_key}'")
    target = by_key[target_key]

    if score >= pass_threshold:
        completed = {n.key for n in ordered if n.status == "completed"} | {target_key}
        status_changes = {target_key: "completed"}
        unlocked = _unlockable(
            [n for n in ordered if n.key != target_key], completed
        )
        for key in unlocked:
            status_changes[key] = "available"
        return AdaptationPlan(
            type="progress",
            reason=f"Scored {score:.0%} on {target.title}; milestone cleared.",
            score=score,
            target_key=target_key,
            gaps=gaps,
            status_changes=status_changes,
            unlocked_keys=unlocked,
        )

    # Weak result: the node reopens for review and downstream nodes stay shut.
    status_changes = {target_key: "needs_review"}
    reintroduced: list[str] = []
    gap_set = set(gaps)
    for node in ordered:
        if node.key == target_key or node.status != "completed":
            continue
        if gap_set & set(node.concept_tags):
            status_changes[node.key] = "needs_review"
            reintroduced.append(node.key)

    # Reordering: reintroduced prerequisites are pulled in front of the failed
    # node so the learner meets them again before retrying it.
    remaining = [n.key for n in ordered if n.key not in reintroduced and n.key != target_key]
    target_position = next(
        (i for i, key in enumerate(remaining) if by_key[key].order_index > target.order_index),
        len(remaining),
    )
    reordered = remaining[:target_position] + reintroduced + [target_key] + remaining[target_position:]

    current_order = [n.key for n in ordered]
    reason = (
        f"Scored {score:.0%} on {target.title} (below {pass_threshold:.0%}). "
        f"Node reopened for review"
    )
    if reintroduced:
        titles = ", ".join(by_key[key].title for key in reintroduced)
        reason += f"; reintroduced earlier topic(s): {titles}"
    if gaps:
        reason += f"; gaps: {', '.join(sorted(gap_set))}"
    reason += "."

    return AdaptationPlan(
        type="reintroduce" if reintroduced else "review",
        reason=reason,
        score=score,
        target_key=target_key,
        gaps=sorted(gap_set),
        status_changes=status_changes,
        reordered_keys=reordered if reintroduced else [],
        order_changed=reordered != current_order,
        reintroduced_keys=reintroduced,
    )

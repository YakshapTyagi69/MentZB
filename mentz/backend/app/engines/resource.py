"""Resource Engine: per-node recommendations with a PostgreSQL-backed cache.

The synopsis's caching claim is implemented literally: repeated lookups for the
same concept tags do not re-run discovery, they increment `lookup_count` on
rows already in PostgreSQL, and Redis holds the assembled response briefly.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.cache import get_cache
from app.core.errors import NotFoundError
from app.models import Resource, RoadmapNode

LEVEL_ORDER = {"beginner": 0, "intermediate": 1, "advanced": 2}


def recommend_resources(
    db: Session,
    concept_tags: list[str] | None = None,
    node_id: uuid.UUID | None = None,
    level: str = "beginner",
    limit: int = 6,
) -> tuple[list[Resource], dict]:
    node_title = None
    if node_id is not None:
        node = db.get(RoadmapNode, node_id)
        if node is None:
            raise NotFoundError(f"Roadmap node {node_id} not found")
        node_title = node.title
        concept_tags = list(node.concept_tags or []) or (concept_tags or [])
    tags = [tag for tag in (concept_tags or []) if tag]

    cache = get_cache()
    cache_key = f"resources:{level}:{','.join(sorted(tags))}:{limit}"
    cached_ids = cache.get(cache_key)

    if cached_ids:
        rows = [db.get(Resource, uuid.UUID(rid)) for rid in cached_ids]
        resources = [row for row in rows if row is not None]
        cache_hit = True
    else:
        statement = select(Resource)
        if tags:
            statement = statement.where(Resource.concept_tag.in_(tags))
        resources = list(db.execute(statement).scalars().all())
        learner_rank = LEVEL_ORDER.get(level, 0)
        resources.sort(
            key=lambda r: (
                abs(LEVEL_ORDER.get(r.level, 0) - learner_rank),
                -r.lookup_count,
                r.title,
            )
        )
        resources = resources[:limit]
        cache.set(cache_key, [str(r.id) for r in resources], ttl_seconds=900)
        cache_hit = False

    for resource in resources:
        resource.lookup_count += 1
        db.add(resource)
    db.commit()

    telemetry = {
        "cache_backend": cache.backend,
        "cache_hit": cache_hit,
        "concept_tags": tags,
        "node_title": node_title,
        "returned": len(resources),
    }
    return resources, telemetry

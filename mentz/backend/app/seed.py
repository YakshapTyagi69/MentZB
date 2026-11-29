"""Demo Mode seeding: schema, catalog, corpus embeddings and a demo learner.

Run:
    python -m app.seed              # seed, refreshing catalog rows
    python -m app.seed --if-empty   # no-op when a demo learner already exists
    python -m app.seed --reembed    # re-embed the corpus for the active model
"""

from __future__ import annotations

import argparse
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import CATALOG_PATH, KNOWLEDGE_DIR, get_settings
from app.core.security import hash_password
from app.db import SessionLocal, init_db
from app.engines.roadmap import generate_roadmap
from app.memory.context import get_or_create_profile
from app.models import Resource, Skill, User
from app.providers.factory import get_embedding_provider, get_llm_provider
from app.rag.store import corpus_count, ingest_corpus

DEMO_EMAIL = "demo@mentz.dev"
DEMO_PASSWORD = "mentzdemo123"
DEMO_NAME = "Demo Learner"
DEMO_GOAL = "Become a backend developer"
DEMO_SKILL_SLUG = "backend-apis"
DEMO_LEVEL = "beginner"
DEMO_HOURS = 6


def seed_catalog(db: Session) -> tuple[int, int]:
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))

    skills = 0
    for entry in catalog["skills"]:
        skill = db.execute(
            select(Skill).where(Skill.slug == entry["slug"])
        ).scalar_one_or_none()
        if skill is None:
            skill = Skill(slug=entry["slug"])
            skills += 1
        skill.name = entry["name"]
        skill.description = entry.get("description", "")
        skill.concept_tags = list(entry.get("concept_tags", []))
        db.add(skill)

    resources = 0
    for entry in catalog["resources"]:
        resource = db.execute(
            select(Resource).where(Resource.url == entry["url"])
        ).scalar_one_or_none()
        if resource is None:
            resource = Resource(url=entry["url"])
            resources += 1
        resource.concept_tag = entry["concept_tag"]
        resource.title = entry["title"]
        resource.kind = entry.get("kind", "doc")
        resource.level = entry.get("level", "beginner")
        resource.source = entry.get("source", "seed")
        resource.description = entry.get("description", "")
        db.add(resource)

    db.commit()
    return skills, resources


def seed_demo_learner(db: Session) -> tuple[User, bool]:
    user = db.execute(
        select(User).where(User.email == DEMO_EMAIL)
    ).scalar_one_or_none()
    if user is not None:
        return user, False

    user = User(
        email=DEMO_EMAIL,
        name=DEMO_NAME,
        hashed_password=hash_password(DEMO_PASSWORD),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    profile = get_or_create_profile(db, user)
    profile.level = DEMO_LEVEL
    profile.hours_per_week = DEMO_HOURS
    db.add(profile)
    db.commit()

    roadmap, _ = generate_roadmap(
        db,
        user,
        goal_title=DEMO_GOAL,
        skill_slug=DEMO_SKILL_SLUG,
        level=DEMO_LEVEL,
        hours_per_week=DEMO_HOURS,
    )
    profile.active_goal_id = roadmap.goal_id
    db.add(profile)
    db.commit()
    return user, True


def run(if_empty: bool = False, reembed: bool = False) -> int:
    settings = get_settings()
    embeddings = get_embedding_provider()
    llm = get_llm_provider()

    init_db()
    db = SessionLocal()
    try:
        existing = db.execute(
            select(User).where(User.email == DEMO_EMAIL)
        ).scalar_one_or_none()
        already_seeded = existing is not None and corpus_count(db, embeddings.name) > 0
        if if_empty and already_seeded and not reembed:
            print(f"[seed] already seeded for {embeddings.name}; nothing to do")
            return 0

        skills, resources = seed_catalog(db)
        chunks = ingest_corpus(db, KNOWLEDGE_DIR, embeddings, replace=reembed)
        user, created = seed_demo_learner(db)

        print(
            f"[seed] mode={settings.mentz_mode} llm={llm.name} "
            f"embeddings={embeddings.name} dim={embeddings.dim}"
        )
        print(f"[seed] catalog: +{skills} skills, +{resources} resources")
        print(
            f"[seed] corpus: {chunks} chunk(s) embedded this run, "
            f"{corpus_count(db, embeddings.name)} total for this model"
        )
        print(
            f"[seed] demo learner {user.email} "
            f"({'created' if created else 'already present'}) "
            f"password={DEMO_PASSWORD}"
        )
        return 0
    finally:
        db.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed the MentZ demo database")
    parser.add_argument(
        "--if-empty",
        action="store_true",
        help="Skip seeding when the demo learner and corpus already exist",
    )
    parser.add_argument(
        "--reembed",
        action="store_true",
        help="Delete and rebuild corpus embeddings for the active model",
    )
    args = parser.parse_args()
    return run(if_empty=args.if_empty, reembed=args.reembed)


if __name__ == "__main__":
    raise SystemExit(main())

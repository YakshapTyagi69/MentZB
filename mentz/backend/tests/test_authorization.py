"""Regression tests for the Phase 1 audit fixes.

Three groups:

1. Pure policy rules (`app.engines.policy`) — no database, always run.
2. Compose / Demo Mode configuration — reads the real `docker-compose.yml`.
3. Database-backed ownership tests — skipped unless a PostgreSQL with pgvector
   is reachable, because `RoadmapNode` uses a real `vector` column.

Nothing here weakens or replaces `tests/test_pure_logic.py`.
"""

from __future__ import annotations

import os
import re
import uuid
from pathlib import Path

import pytest

from app.engines.policy import (
    ASSESSABLE_STATUSES,
    blocked_reason,
    is_assessable,
    owns_node,
    status_after_generate,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
COMPOSE_FILE = REPO_ROOT / "docker-compose.yml"


# --------------------------------------------------------------------------
# 1. Pure policy
# --------------------------------------------------------------------------


@pytest.mark.parametrize("status", ["available", "in_progress", "needs_review"])
def test_reachable_statuses_are_assessable(status: str) -> None:
    assert is_assessable(status)


@pytest.mark.parametrize("status", ["locked", "completed", "", "bogus"])
def test_locked_and_completed_nodes_are_not_assessable(status: str) -> None:
    assert not is_assessable(status)


def test_assessable_statuses_never_include_locked() -> None:
    assert "locked" not in ASSESSABLE_STATUSES


def test_locked_node_is_not_promoted_by_generating_an_assessment() -> None:
    # The audit finding: calling the assessment endpoint must not unlock work.
    assert status_after_generate("locked") == "locked"


def test_available_node_starts_when_an_assessment_is_generated() -> None:
    assert status_after_generate("available") == "in_progress"


@pytest.mark.parametrize("status", ["in_progress", "needs_review", "completed"])
def test_other_statuses_are_left_alone(status: str) -> None:
    assert status_after_generate(status) == status


def test_blocked_reason_names_the_node_and_the_cause() -> None:
    message = blocked_reason("locked", "Stateless auth")
    assert "Stateless auth" in message
    assert "locked" in message


def test_owns_node_matches_only_the_same_owner() -> None:
    mine = uuid.uuid4()
    theirs = uuid.uuid4()
    assert owns_node(mine, mine)
    assert owns_node(str(mine), mine)  # UUID vs str must still match
    assert not owns_node(theirs, mine)


def test_owns_node_rejects_missing_ids() -> None:
    assert not owns_node(None, uuid.uuid4())
    assert not owns_node(uuid.uuid4(), None)
    assert not owns_node(None, None)


# --------------------------------------------------------------------------
# 2. Demo Mode needs no .env
# --------------------------------------------------------------------------


def test_compose_declares_no_env_file() -> None:
    compose = COMPOSE_FILE.read_text(encoding="utf-8")
    assert re.search(r"^\s*env_file\s*:", compose, re.MULTILINE) is None


def test_compose_backend_defaults_to_demo_mode() -> None:
    compose = COMPOSE_FILE.read_text(encoding="utf-8")
    assert "MENTZ_MODE: ${MENTZ_MODE:-demo}" in compose


def test_every_interpolated_compose_variable_has_a_default() -> None:
    compose = COMPOSE_FILE.read_text(encoding="utf-8")
    # `${VAR}` without `:-default` would make a fresh checkout depend on .env.
    bare = [
        match.group(0)
        for match in re.finditer(r"\$\{[^}]+\}", compose)
        if ":-" not in match.group(0)
    ]
    assert bare == []


def test_compose_sets_no_api_key() -> None:
    compose = COMPOSE_FILE.read_text(encoding="utf-8")
    assert "LLM_API_KEY" not in compose


def test_settings_load_without_an_env_file(tmp_path, monkeypatch) -> None:
    from app.config import Settings

    for key in list(os.environ):
        if key.startswith(("MENTZ_", "LLM_", "EMBEDDING_", "JWT_", "DATABASE_")):
            monkeypatch.delenv(key, raising=False)
    monkeypatch.chdir(tmp_path)  # a directory with no .env at all

    settings = Settings()
    assert settings.mentz_mode == "demo"
    assert settings.llm_provider == "local"
    assert settings.embedding_provider == "local"
    assert settings.llm_api_key is None


# --------------------------------------------------------------------------
# 2b. Dependency pinning / password hashing
# --------------------------------------------------------------------------

REQUIREMENTS = Path(__file__).resolve().parents[1] / "requirements.txt"


def _requirement_lines() -> list[str]:
    return [
        line.strip()
        for line in REQUIREMENTS.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def test_bcrypt_is_explicitly_pinned() -> None:
    # Passlib 1.7.4 reads bcrypt.__about__.__version__, removed in bcrypt 4.x.
    # An unpinned bcrypt breaks demo-user seeding inside Docker.
    assert "bcrypt==3.2.2" in _requirement_lines()


def test_passlib_pin_is_unchanged() -> None:
    assert "passlib[bcrypt]==1.7.4" in _requirement_lines()


def test_no_floating_bcrypt_requirement() -> None:
    floating = [
        line
        for line in _requirement_lines()
        if line.lower().startswith("bcrypt") and line != "bcrypt==3.2.2"
    ]
    assert floating == []


def test_demo_password_hashes_and_verifies() -> None:
    """The exact failure point of the Docker boot: hashing the demo password."""
    pytest.importorskip("passlib")
    pytest.importorskip("bcrypt")
    from app.core.security import hash_password, verify_password

    digest = hash_password("mentzdemo123")
    assert digest and digest != "mentzdemo123"
    assert verify_password("mentzdemo123", digest)
    assert not verify_password("wrong-password", digest)


def test_demo_password_is_unchanged() -> None:
    pytest.importorskip("sqlalchemy")
    from app.seed import DEMO_PASSWORD

    assert DEMO_PASSWORD == "mentzdemo123"


# --------------------------------------------------------------------------
# 3. Cross-learner access (needs PostgreSQL + pgvector)
# --------------------------------------------------------------------------


def _database_available() -> bool:
    try:
        from app.db import database_ready
    except Exception:  # pragma: no cover - dependencies missing
        return False
    try:
        return bool(database_ready())
    except Exception:  # pragma: no cover - server unreachable
        return False


requires_db = pytest.mark.skipif(
    not _database_available(),
    reason="needs a reachable PostgreSQL with the vector extension",
)


@pytest.fixture()
def two_learners():
    from app.db import SessionLocal, init_db
    from app.engines.roadmap import generate_roadmap
    from app.core.security import hash_password
    from app.models import User

    init_db()
    db = SessionLocal()
    made = []
    for label in ("owner", "intruder"):
        user = User(
            email=f"{label}-{uuid.uuid4().hex[:8]}@authz.test",
            hashed_password=hash_password("authz-test-pw"),
            full_name=f"{label.title()} Learner",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        made.append(user)

    owner, intruder = made
    roadmap, _ = generate_roadmap(
        db, owner, "Become a backend developer", "backend-apis", level="beginner"
    )
    try:
        yield db, owner, intruder, roadmap
    finally:
        db.close()


@requires_db
def test_other_learner_cannot_resolve_a_node(two_learners) -> None:
    from app.core.errors import AuthorizationError
    from app.services.authz import get_owned_node

    db, owner, intruder, roadmap = two_learners
    node = roadmap.nodes[0]

    assert get_owned_node(db, owner, node.id).id == node.id
    with pytest.raises(AuthorizationError) as excinfo:
        get_owned_node(db, intruder, node.id)
    assert excinfo.value.status_code == 403


@requires_db
def test_unknown_node_id_is_a_404(two_learners) -> None:
    from app.core.errors import NotFoundError
    from app.services.authz import get_owned_node

    db, owner, _intruder, _roadmap = two_learners
    with pytest.raises(NotFoundError):
        get_owned_node(db, owner, uuid.uuid4())


@requires_db
def test_locked_node_cannot_be_assessed_and_stays_locked(two_learners) -> None:
    from app.core.errors import AssessmentUnavailableError
    from app.engines.assessment import generate_assessment
    from app.memory.context import build_context
    from app.orchestrator.trace import TraceRecorder
    from app.config import get_settings

    db, owner, _intruder, roadmap = two_learners
    locked = next(node for node in roadmap.nodes if node.status == "locked")
    settings = get_settings()
    trace = TraceRecorder(
        mode=settings.mentz_mode,
        llm_provider=settings.llm_name,
        embedding_provider=settings.embedding_name,
    )
    context = build_context(db, owner)

    with pytest.raises(AssessmentUnavailableError):
        generate_assessment(db, owner, context, trace, node_id=locked.id)

    db.refresh(locked)
    assert locked.status == "locked"


@requires_db
def test_completed_node_cannot_be_assessed_and_stays_completed(two_learners) -> None:
    from app.core.errors import AssessmentUnavailableError
    from app.engines.assessment import generate_assessment
    from app.memory.context import build_context
    from app.orchestrator.trace import TraceRecorder
    from app.config import get_settings

    db, owner, _intruder, roadmap = two_learners
    node = roadmap.nodes[0]
    node.status = "completed"
    db.add(node)
    db.commit()

    settings = get_settings()
    trace = TraceRecorder(
        mode=settings.mentz_mode,
        llm_provider=settings.llm_name,
        embedding_provider=settings.embedding_name,
    )
    context = build_context(db, owner)

    with pytest.raises(AssessmentUnavailableError):
        generate_assessment(db, owner, context, trace, node_id=node.id)

    db.refresh(node)
    assert node.status == "completed"


@requires_db
def test_demo_seeding_creates_a_loginable_demo_learner(two_learners) -> None:
    """Proves Passlib/bcrypt work end to end against the real database."""
    from sqlalchemy import select

    from app.core.security import verify_password
    from app.models import User
    from app.seed import DEMO_EMAIL, DEMO_PASSWORD, run

    db, _owner, _intruder, _roadmap = two_learners
    run(if_empty=True, reembed=False)
    demo = db.execute(select(User).where(User.email == DEMO_EMAIL)).scalar_one()
    assert verify_password(DEMO_PASSWORD, demo.hashed_password)


@requires_db
def test_learner_cannot_assess_another_learners_node(two_learners) -> None:
    from app.core.errors import AuthorizationError
    from app.engines.assessment import generate_assessment
    from app.memory.context import build_context
    from app.orchestrator.trace import TraceRecorder
    from app.config import get_settings

    db, _owner, intruder, roadmap = two_learners
    target = roadmap.nodes[0]
    settings = get_settings()
    trace = TraceRecorder(
        mode=settings.mentz_mode,
        llm_provider=settings.llm_name,
        embedding_provider=settings.embedding_name,
    )
    context = build_context(db, intruder)

    with pytest.raises(AuthorizationError):
        generate_assessment(db, intruder, context, trace, node_id=target.id)


@requires_db
def test_learner_cannot_request_resources_for_another_learners_node(
    two_learners,
) -> None:
    from app.core.errors import AuthorizationError
    from app.services.authz import get_owned_node

    db, _owner, intruder, roadmap = two_learners
    with pytest.raises(AuthorizationError):
        get_owned_node(db, intruder, roadmap.nodes[0].id)

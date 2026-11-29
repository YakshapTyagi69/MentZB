"""Aggregated learner progress."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import current_user, get_db
from app.memory.context import build_context
from app.models import User
from app.services.progress import build_progress

router = APIRouter(prefix="/api/progress", tags=["progress"])


@router.get("")
def read_progress(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    context = build_context(db, user)
    return build_progress(db, user, context)

"""Learner context: the shared state every engine reads and writes."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import current_user, get_db
from app.config import get_settings
from app.engines.roadmap import serialize_roadmap
from app.memory.context import build_context, get_or_create_profile
from app.models import User
from app.providers.factory import get_embedding_provider, get_llm_provider
from app.schemas import LearnerContextOut, ProfileOut, ProfileUpdate
from app.services.serialize import serialize_profile

router = APIRouter(prefix="/api/learner", tags=["learner"])


@router.get("/context", response_model=LearnerContextOut)
def read_context(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> LearnerContextOut:
    settings = get_settings()
    profile = get_or_create_profile(db, user)
    context = build_context(db, user, buffer_size=settings.chat_buffer_size)
    embeddings = get_embedding_provider()
    llm = get_llm_provider()
    return LearnerContextOut(
        profile=ProfileOut(**serialize_profile(profile)),
        context=context.as_payload(),
        roadmap=(
            serialize_roadmap(context.roadmap) if context.roadmap is not None else None
        ),
        recent_messages=[
            {"role": message.role, "content": message.content, "engine": message.engine}
            for message in context.recent_messages
        ],
        providers={
            "mode": settings.mentz_mode,
            "llm": llm.name,
            "requires_network": llm.requires_network,
            "embedding_model": embeddings.name,
            "embedding_dim": embeddings.dim,
            "retrieval_top_k": settings.retrieval_top_k,
            "chat_buffer_size": settings.chat_buffer_size,
        },
    )


@router.patch("/profile", response_model=ProfileOut)
def update_profile(
    payload: ProfileUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> ProfileOut:
    profile = get_or_create_profile(db, user)
    if payload.level is not None:
        profile.level = payload.level
    if payload.hours_per_week is not None:
        profile.hours_per_week = payload.hours_per_week
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return ProfileOut(**serialize_profile(profile))

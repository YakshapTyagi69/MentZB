"""FastAPI application wiring."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import (
    assessments,
    auth,
    learner,
    orchestrator,
    progress,
    resources,
    roadmaps,
)
from app.config import get_settings
from app.core.cache import get_cache
from app.core.errors import register_error_handlers
from app.db import SessionLocal, database_ready, init_db
from app.providers.factory import get_embedding_provider, get_llm_provider
from app.rag.store import corpus_count
from app.schemas import HealthResponse

settings = get_settings()

app = FastAPI(
    title="MentZ API",
    version="0.1.0",
    description=(
        "Orchestrated AI learning mentor: roadmap, tutor, resource and "
        "assessment engines over a shared learner context layer."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

register_error_handlers(app)

for router in (
    auth.router,
    orchestrator.router,
    roadmaps.router,
    assessments.router,
    resources.router,
    progress.router,
    learner.router,
):
    app.include_router(router)


@app.on_event("startup")
def on_startup() -> None:
    if database_ready():
        init_db()


@app.get("/health", response_model=HealthResponse, tags=["system"])
def health() -> HealthResponse:
    embeddings = get_embedding_provider()
    llm = get_llm_provider()
    ready = database_ready()
    chunks: int | None = None
    if ready:
        db = SessionLocal()
        try:
            chunks = corpus_count(db, embeddings.name)
        finally:
            db.close()
    return HealthResponse(
        status="ok" if ready else "degraded",
        mode=settings.mentz_mode,
        database="connected" if ready else "unreachable",
        corpus_chunks=chunks,
        embedding_model=embeddings.name,
        embedding_dim=embeddings.dim,
        llm=llm.name,
        requires_network=llm.requires_network,
        cache_backend=get_cache().backend,
    )

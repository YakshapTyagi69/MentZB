"""Request models and response envelopes for the HTTP layer.

Requests are validated strictly (Pydantic is the only way data enters the
system). Responses are assembled by the engine serializers, so the response
models here stay deliberately structural rather than duplicating every field.
"""

from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field

Level = Literal["beginner", "intermediate", "advanced"]
Intent = Literal["tutor", "roadmap", "resource", "assessment", "progress"]


# ------------------------------------------------------------------------ auth
class SignupRequest(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=128)
    level: Level = "beginner"
    hours_per_week: int = Field(default=5, ge=1, le=60)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    id: str
    email: str
    name: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# --------------------------------------------------------------------- learner
class ProfileUpdate(BaseModel):
    level: Level | None = None
    hours_per_week: int | None = Field(default=None, ge=1, le=60)


class ProfileOut(BaseModel):
    id: str
    level: str
    hours_per_week: int
    weak_areas: list[str] = Field(default_factory=list)
    strengths: list[str] = Field(default_factory=list)
    active_goal_id: str | None = None


class LearnerContextOut(BaseModel):
    profile: ProfileOut
    context: dict[str, Any]
    roadmap: dict[str, Any] | None = None
    recent_messages: list[dict[str, Any]] = Field(default_factory=list)
    providers: dict[str, Any] = Field(default_factory=dict)


# --------------------------------------------------------------------- roadmap
class RoadmapGenerateRequest(BaseModel):
    goal_title: str = Field(min_length=3, max_length=200)
    skill_slug: str = Field(default="", max_length=80)
    level: Level | None = None
    hours_per_week: int | None = Field(default=None, ge=1, le=60)
    goal_id: uuid.UUID | None = None


class RoadmapResponse(BaseModel):
    roadmap: dict[str, Any]
    telemetry: dict[str, Any] = Field(default_factory=dict)


# ------------------------------------------------------------------ assessment
class AssessmentGenerateRequest(BaseModel):
    node_id: uuid.UUID | None = None
    question_count: int | None = Field(default=None, ge=1, le=10)


class AssessmentAnswer(BaseModel):
    question_id: str
    selected_option: str


class AssessmentSubmitRequest(BaseModel):
    assessment_id: uuid.UUID
    answers: list[AssessmentAnswer] = Field(min_length=1)


class AssessmentResponse(BaseModel):
    assessment: dict[str, Any]
    telemetry: dict[str, Any] = Field(default_factory=dict)


class AssessmentResultResponse(BaseModel):
    result: dict[str, Any]
    adaptation: dict[str, Any] | None = None
    roadmap: dict[str, Any] | None = None
    telemetry: dict[str, Any] = Field(default_factory=dict)


# -------------------------------------------------------------------- resource
class ResourceRecommendRequest(BaseModel):
    node_id: uuid.UUID | None = None
    concept_tags: list[str] = Field(default_factory=list)
    limit: int = Field(default=6, ge=1, le=20)


class ResourceResponse(BaseModel):
    resources: list[dict[str, Any]]
    telemetry: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------- orchestrator
class OrchestratorQueryRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    intent: Intent | None = None
    goal_id: uuid.UUID | None = None
    current_node_id: uuid.UUID | None = None


class OrchestratorResponse(BaseModel):
    engine: str
    intent: str
    intent_source: str
    answer: str
    data: dict[str, Any] = Field(default_factory=dict)
    retrieved_chunks: list[dict[str, Any]] = Field(default_factory=list)
    context: dict[str, Any] = Field(default_factory=dict)
    adaptation: dict[str, Any] | None = None
    trace: dict[str, Any] = Field(default_factory=dict)
    latency_ms: int


class HealthResponse(BaseModel):
    status: str
    mode: str
    database: str
    corpus_chunks: int | None = None
    embedding_model: str
    embedding_dim: int
    llm: str
    requires_network: bool
    cache_backend: str

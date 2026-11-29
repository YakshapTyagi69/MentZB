"""Provider interfaces shared by Demo Mode and Real Mode.

What is shared between modes is this contract plus everything above it —
retrieval, context assembly, adaptation, persistence and telemetry. What
differs is the implementation behind these methods. Demo Mode never issues a
network call; Real Mode never changes the orchestration around it.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from app.llm_types import (
    QuizDraft,
    QuizDraftRequest,
    RoadmapDraft,
    RoadmapDraftRequest,
    TutorAnswerDraft,
    TutorAnswerRequest,
)


class EmbeddingProvider(ABC):
    name: str
    dim: int

    @abstractmethod
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        ...

    @abstractmethod
    def embed_query(self, text: str) -> list[float]:
        ...


class LLMProvider(ABC):
    name: str
    requires_network: bool

    @abstractmethod
    def generate_roadmap(self, request: RoadmapDraftRequest) -> RoadmapDraft:
        ...

    @abstractmethod
    def generate_quiz(self, request: QuizDraftRequest) -> QuizDraft:
        ...

    @abstractmethod
    def tutor_answer(self, request: TutorAnswerRequest) -> TutorAnswerDraft:
        ...

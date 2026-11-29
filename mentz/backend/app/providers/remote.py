"""Real Mode providers: an OpenAI-compatible HTTP LLM and embedding client.

Structural output is requested as JSON and then validated against the same
Pydantic models the local provider returns, with one repair retry. If the
model cannot produce schema-valid JSON twice, the request fails loudly rather
than degrading into free text the frontend cannot render.
"""

from __future__ import annotations

import json

import httpx
from pydantic import BaseModel, ValidationError

from app.core.errors import MentzError
from app.llm_types import (
    QuizDraft,
    QuizDraftRequest,
    RoadmapDraft,
    RoadmapDraftRequest,
    TutorAnswerDraft,
    TutorAnswerRequest,
)
from app.providers.base import EmbeddingProvider, LLMProvider

TIMEOUT = httpx.Timeout(60.0, connect=10.0)

ROADMAP_SYSTEM = (
    "You are MentZ's roadmap planner. Return ONLY JSON matching the schema. "
    "Nodes must form a DAG: every prerequisite must be the key of another node "
    "in the same response, and cycles are forbidden."
)
TUTOR_SYSTEM = (
    "You are MentZ's tutor. Answer ONLY using the supplied context chunks. "
    "If the chunks do not contain the answer, say so explicitly. "
    "Cite chunk ids you used in used_chunk_ids. Return ONLY JSON."
)
QUIZ_SYSTEM = (
    "You are MentZ's assessment engine. Write multiple-choice questions that can "
    "be answered from the supplied chunks alone. Every question must set "
    "source_chunk_id to the chunk it came from. Return ONLY JSON."
)


class OpenAICompatibleEmbeddings(EmbeddingProvider):
    def __init__(self, base_url: str, api_key: str, model: str, dim: int) -> None:
        self.name = model
        self.dim = dim
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model

    def _post(self, texts: list[str]) -> list[list[float]]:
        response = httpx.post(
            f"{self._base_url}/embeddings",
            headers={"Authorization": f"Bearer {self._api_key}"},
            json={"model": self._model, "input": texts},
            timeout=TIMEOUT,
        )
        if response.status_code >= 400:
            raise MentzError(
                "embedding_provider_error",
                f"Embedding provider returned {response.status_code}",
                status_code=502,
            )
        payload = response.json()
        ordered = sorted(payload["data"], key=lambda item: item["index"])
        return [item["embedding"] for item in ordered]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), 64):
            vectors.extend(self._post(texts[start : start + 64]))
        return vectors

    def embed_query(self, text: str) -> list[float]:
        return self._post([text])[0]


class OpenAICompatibleLLM(LLMProvider):
    requires_network = True

    def __init__(self, base_url: str, api_key: str, model: str) -> None:
        self.name = model
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model

    def _chat_json(self, system: str, user: str) -> str:
        response = httpx.post(
            f"{self._base_url}/chat/completions",
            headers={"Authorization": f"Bearer {self._api_key}"},
            json={
                "model": self._model,
                "temperature": 0.2,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            },
            timeout=TIMEOUT,
        )
        if response.status_code >= 400:
            raise MentzError(
                "llm_provider_error",
                f"LLM provider returned {response.status_code}",
                status_code=502,
            )
        return response.json()["choices"][0]["message"]["content"]

    def _structured(self, system: str, user: str, model: type[BaseModel]) -> BaseModel:
        schema = json.dumps(model.model_json_schema())
        prompt = f"{user}\n\nJSON schema to satisfy:\n{schema}"
        raw = self._chat_json(system, prompt)
        try:
            return model.model_validate_json(raw)
        except ValidationError as first_error:
            repair = (
                f"{prompt}\n\nYour previous reply was invalid:\n{raw}\n\n"
                f"Validation errors:\n{first_error}\n\nReturn corrected JSON only."
            )
            retry = self._chat_json(system, repair)
            try:
                return model.model_validate_json(retry)
            except ValidationError as second_error:
                raise MentzError(
                    "llm_schema_error",
                    f"Provider could not produce schema-valid JSON: {second_error}",
                    status_code=502,
                ) from second_error

    def generate_roadmap(self, request: RoadmapDraftRequest) -> RoadmapDraft:
        user = (
            f"Goal: {request.goal_title}\nSkill: {request.skill_slug}\n"
            f"Level: {request.level}\nHours per week: {request.hours_per_week}\n"
            f"Known weak areas: {', '.join(request.weak_areas) or 'none'}\n"
            f"Concept tags available in the knowledge base: "
            f"{', '.join(request.available_concept_tags) or 'none'}"
        )
        return self._structured(ROADMAP_SYSTEM, user, RoadmapDraft)  # type: ignore[return-value]

    def tutor_answer(self, request: TutorAnswerRequest) -> TutorAnswerDraft:
        context_blocks = "\n\n".join(
            f"[chunk_id={c.chunk_id} doc={c.doc_title} section={c.section} "
            f"similarity={c.similarity:.3f}]\n{c.content}"
            for c in request.chunks
        )
        history = "\n".join(
            f"{m.get('role', 'user')}: {m.get('content', '')}" for m in request.recent_messages
        )
        user = (
            f"Learner goal: {request.goal_title or 'unset'}\n"
            f"Current node: {request.node_title or 'unset'}\n"
            f"Level: {request.level}\n"
            f"Weak areas: {', '.join(request.weak_areas) or 'none'}\n"
            f"Recent messages:\n{history or 'none'}\n\n"
            f"Retrieved context:\n{context_blocks or 'none'}\n\n"
            f"Question: {request.question}"
        )
        return self._structured(TUTOR_SYSTEM, user, TutorAnswerDraft)  # type: ignore[return-value]

    def generate_quiz(self, request: QuizDraftRequest) -> QuizDraft:
        context_blocks = "\n\n".join(
            f"[chunk_id={c.chunk_id} doc={c.doc_title}]\n{c.content}" for c in request.chunks
        )
        user = (
            f"Topic: {request.node_title}\nLevel: {request.level}\n"
            f"Concept tags: {', '.join(request.concept_tags)}\n"
            f"Write exactly {request.question_count} questions.\n\n"
            f"Chunks:\n{context_blocks or 'none'}"
        )
        return self._structured(QUIZ_SYSTEM, user, QuizDraft)  # type: ignore[return-value]

"""Provider-facing contracts.

These are the types every LLM/embedding implementation must satisfy. Demo and
Real Mode share these *interfaces and orchestration*, not their internals: the
local implementation composes grounded answers deterministically from the
retrieved corpus, the remote one prompts a hosted model and validates the JSON
it returns against the same Pydantic models.
"""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class RetrievedChunkRef(BaseModel):
    chunk_id: str
    doc_slug: str
    doc_title: str
    section: str = ""
    chunk_index: int
    content: str
    similarity: float
    concept_tags: list[str] = Field(default_factory=list)


class RoadmapNodeDraft(BaseModel):
    key: str
    title: str
    summary: str
    prerequisites: list[str] = Field(default_factory=list)
    concept_tags: list[str] = Field(default_factory=list)
    estimated_hours: float = 2.0

    @field_validator("key")
    @classmethod
    def _slug_key(cls, value: str) -> str:
        cleaned = value.strip().lower().replace(" ", "-")
        if not cleaned:
            raise ValueError("node key must not be empty")
        return cleaned


class RoadmapDraft(BaseModel):
    title: str
    summary: str
    nodes: list[RoadmapNodeDraft]

    @field_validator("nodes")
    @classmethod
    def _validate_dag(cls, nodes: list[RoadmapNodeDraft]) -> list[RoadmapNodeDraft]:
        if not nodes:
            raise ValueError("roadmap must contain at least one node")
        keys = [n.key for n in nodes]
        if len(set(keys)) != len(keys):
            raise ValueError("duplicate node keys in roadmap")
        key_set = set(keys)
        edges = {n.key: [p for p in n.prerequisites] for n in nodes}
        for key, prereqs in edges.items():
            for prereq in prereqs:
                if prereq not in key_set:
                    raise ValueError(f"node '{key}' references unknown prerequisite '{prereq}'")
                if prereq == key:
                    raise ValueError(f"node '{key}' is its own prerequisite")
        # Kahn's algorithm: a roadmap that is not a DAG is rejected outright.
        indegree = {key: len(prereqs) for key, prereqs in edges.items()}
        dependents: dict[str, list[str]] = {key: [] for key in edges}
        for key, prereqs in edges.items():
            for prereq in prereqs:
                dependents[prereq].append(key)
        queue = [key for key, deg in indegree.items() if deg == 0]
        visited = 0
        while queue:
            current = queue.pop()
            visited += 1
            for dependent in dependents[current]:
                indegree[dependent] -= 1
                if indegree[dependent] == 0:
                    queue.append(dependent)
        if visited != len(edges):
            raise ValueError("roadmap prerequisites contain a cycle")
        return nodes


class RoadmapDraftRequest(BaseModel):
    goal_title: str
    skill_slug: str
    level: str
    hours_per_week: int
    weak_areas: list[str] = Field(default_factory=list)
    available_concept_tags: list[str] = Field(default_factory=list)


class QuizOption(BaseModel):
    key: str
    text: str


class QuizQuestion(BaseModel):
    id: str
    concept_tag: str
    prompt: str
    options: list[QuizOption]
    correct_option: str
    explanation: str
    source_chunk_id: str | None = None
    source_doc: str | None = None

    @field_validator("options")
    @classmethod
    def _min_options(cls, options: list[QuizOption]) -> list[QuizOption]:
        if len(options) < 2:
            raise ValueError("a question needs at least two options")
        return options


class QuizDraft(BaseModel):
    questions: list[QuizQuestion]


class QuizDraftRequest(BaseModel):
    node_title: str
    concept_tags: list[str]
    level: str
    question_count: int = 4
    chunks: list[RetrievedChunkRef] = Field(default_factory=list)


class TutorAnswerRequest(BaseModel):
    question: str
    goal_title: str | None = None
    node_title: str | None = None
    level: str = "beginner"
    weak_areas: list[str] = Field(default_factory=list)
    recent_messages: list[dict] = Field(default_factory=list)
    chunks: list[RetrievedChunkRef] = Field(default_factory=list)


class TutorAnswerDraft(BaseModel):
    answer: str
    used_chunk_ids: list[str] = Field(default_factory=list)
    follow_up: str | None = None

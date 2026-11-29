"""Credential-free provider implementations used by Demo Mode.

Honest description of what these are:

* `HashingEmbeddingProvider` is a deterministic hashed bag-of-words vectoriser
  (unigrams + bigrams, sublinear term frequency, signed hashing, L2 norm). It
  is not a neural sentence-transformer and does not claim to be one. It is a
  real vectoriser producing real cosine similarities over a real corpus.
* `LocalCorpusLLM` composes answers *extractively* from retrieved chunks and
  builds structured roadmaps/quizzes deterministically. It generates no text
  that is not derived from the corpus or the curriculum file, which is exactly
  why demo citations can never be fabricated.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from pathlib import Path

from app.config import LOCAL_EMBEDDING_DIM, LOCAL_EMBEDDING_NAME, LOCAL_LLM_NAME
from app.llm_types import (
    QuizDraft,
    QuizDraftRequest,
    QuizOption,
    QuizQuestion,
    RetrievedChunkRef,
    RoadmapDraft,
    RoadmapDraftRequest,
    RoadmapNodeDraft,
    TutorAnswerDraft,
    TutorAnswerRequest,
)
from app.providers.base import EmbeddingProvider, LLMProvider

TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_+#.\-]*")
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9`])")
DEFINITION_RE = re.compile(r"^(?P<subject>.{3,60}?)\s+(?:is|are|means|refers to)\s+(?P<body>.+)$")

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "can", "do", "does",
    "for", "from", "how", "i", "in", "is", "it", "its", "me", "of", "on", "or",
    "tell", "that", "the", "then", "this", "to", "use", "used", "was", "what",
    "when", "which", "why", "with", "you", "your",
}


def tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall(text.lower())


def content_tokens(text: str) -> set[str]:
    return {t for t in tokenize(text) if t not in STOPWORDS and len(t) > 2}


class HashingEmbeddingProvider(EmbeddingProvider):
    name = LOCAL_EMBEDDING_NAME

    def __init__(self, dim: int = LOCAL_EMBEDDING_DIM) -> None:
        self.dim = dim

    def _bucket(self, token: str) -> tuple[int, float]:
        digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
        value = int.from_bytes(digest, "big")
        index = value % self.dim
        sign = 1.0 if (value >> 61) & 1 else -1.0
        return index, sign

    def _vectorise(self, text: str) -> list[float]:
        tokens = tokenize(text)
        if not tokens:
            return [0.0] * self.dim
        grams = list(tokens)
        grams.extend(f"{a}_{b}" for a, b in zip(tokens, tokens[1:]))
        counts = Counter(g for g in grams if g not in STOPWORDS)
        vector = [0.0] * self.dim
        for token, count in counts.items():
            index, sign = self._bucket(token)
            vector[index] += sign * (1.0 + math.log(count))
        norm = math.sqrt(sum(v * v for v in vector))
        if norm == 0.0:
            return vector
        return [v / norm for v in vector]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vectorise(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vectorise(text)


class LocalCorpusLLM(LLMProvider):
    name = LOCAL_LLM_NAME
    requires_network = False

    def __init__(self, curriculum_path: Path) -> None:
        self._curriculum_path = curriculum_path
        self._curriculum: dict = json.loads(curriculum_path.read_text(encoding="utf-8"))

    # ---------------------------------------------------------------- roadmap
    def _select_track(self, request: RoadmapDraftRequest) -> dict:
        tracks: dict[str, dict] = self._curriculum["tracks"]
        if request.skill_slug in tracks:
            return tracks[request.skill_slug]
        goal_tokens = content_tokens(request.goal_title)
        best_slug = self._curriculum["default_track"]
        best_score = 0
        for slug, track in tracks.items():
            keywords = {k.lower() for k in track.get("keywords", [])}
            score = len(goal_tokens & keywords)
            if score > best_score:
                best_score = score
                best_slug = slug
        return tracks[best_slug]

    def generate_roadmap(self, request: RoadmapDraftRequest) -> RoadmapDraft:
        track = self._select_track(request)
        level_rank = {"beginner": 0, "intermediate": 1, "advanced": 2}
        learner_rank = level_rank.get(request.level, 0)

        nodes: list[RoadmapNodeDraft] = []
        included: set[str] = set()
        for raw in track["nodes"]:
            node_rank = level_rank.get(raw.get("min_level", "beginner"), 0)
            is_weak = bool(set(raw.get("concept_tags", [])) & set(request.weak_areas))
            # Learners above a node's level skip it unless it is a known weak area.
            if node_rank < learner_rank and not is_weak and raw.get("skippable", True):
                continue
            included.add(raw["key"])
            nodes.append(
                RoadmapNodeDraft(
                    key=raw["key"],
                    title=raw["title"],
                    summary=raw["summary"],
                    prerequisites=list(raw.get("prerequisites", [])),
                    concept_tags=list(raw.get("concept_tags", [])),
                    estimated_hours=float(raw.get("estimated_hours", 2.0)),
                )
            )

        if not nodes:  # every node was skipped; keep the terminal ones
            nodes = [
                RoadmapNodeDraft(
                    key=raw["key"],
                    title=raw["title"],
                    summary=raw["summary"],
                    prerequisites=[],
                    concept_tags=list(raw.get("concept_tags", [])),
                    estimated_hours=float(raw.get("estimated_hours", 2.0)),
                )
                for raw in track["nodes"][-2:]
            ]
            included = {n.key for n in nodes}

        # Prerequisites pointing at skipped nodes are rewired, never left dangling.
        for node in nodes:
            node.prerequisites = [p for p in node.prerequisites if p in included]

        weeks = max(1, math.ceil(sum(n.estimated_hours for n in nodes) / max(1, request.hours_per_week)))
        summary = (
            f"{len(nodes)} milestones for a {request.level} learner at "
            f"{request.hours_per_week} h/week (about {weeks} weeks). "
            f"Track: {track['title']}."
        )
        if request.weak_areas:
            summary += f" Weak areas kept in scope: {', '.join(sorted(set(request.weak_areas)))}."
        return RoadmapDraft(title=request.goal_title, summary=summary, nodes=nodes)

    # ------------------------------------------------------------------ tutor
    def tutor_answer(self, request: TutorAnswerRequest) -> TutorAnswerDraft:
        if not request.chunks:
            return TutorAnswerDraft(
                answer=(
                    "I could not find anything in the indexed knowledge corpus that "
                    "covers this question, so I will not answer it from memory. "
                    "Try a topic covered by the seeded corpus, or add a document to "
                    "backend/data/knowledge/ and re-run the seeder."
                ),
                used_chunk_ids=[],
                follow_up=None,
            )

        query_tokens = content_tokens(request.question)
        scored: list[tuple[float, str, RetrievedChunkRef]] = []
        for chunk in request.chunks:
            for sentence in [s.strip() for s in SENTENCE_RE.split(chunk.content) if s.strip()]:
                overlap = len(query_tokens & content_tokens(sentence))
                score = overlap + chunk.similarity
                scored.append((score, sentence, chunk))
        scored.sort(key=lambda item: item[0], reverse=True)

        selected: list[tuple[str, RetrievedChunkRef]] = []
        seen: set[str] = set()
        for _, sentence, chunk in scored:
            if sentence in seen:
                continue
            seen.add(sentence)
            selected.append((sentence, chunk))
            if len(selected) == 3:
                break

        header_topic = request.node_title or (request.goal_title or "your current topic")
        lines = [f"Here is what the indexed material says about your question, in the context of **{header_topic}**:", ""]
        for sentence, chunk in selected:
            lines.append(f"- {sentence} — *{chunk.doc_title} § {chunk.section}* (similarity {chunk.similarity:.3f})")
        if request.weak_areas:
            overlapping = sorted(set(request.weak_areas) & {t for c in request.chunks for t in c.concept_tags})
            if overlapping:
                lines.append("")
                lines.append(
                    f"Your profile flags **{', '.join(overlapping)}** as a weak area, so this is worth re-testing after you read the sources above."
                )
        follow_up = f"Want a short practice question on {header_topic}?"
        lines.append("")
        lines.append(follow_up)
        used = list(dict.fromkeys(chunk.chunk_id for _, chunk in selected))
        return TutorAnswerDraft(answer="\n".join(lines), used_chunk_ids=used, follow_up=follow_up)

    # ------------------------------------------------------------------- quiz
    def generate_quiz(self, request: QuizDraftRequest) -> QuizDraft:
        facts: list[tuple[str, str, RetrievedChunkRef]] = []  # subject, sentence, chunk
        for chunk in request.chunks:
            for sentence in [s.strip() for s in SENTENCE_RE.split(chunk.content) if s.strip()]:
                match = DEFINITION_RE.match(sentence)
                if not match:
                    continue
                subject = match.group("subject").strip(" `*")
                if len(subject.split()) > 6 or len(sentence.split()) < 6:
                    continue
                facts.append((subject, sentence, chunk))

        questions: list[QuizQuestion] = []
        for position, (subject, sentence, chunk) in enumerate(facts):
            if len(questions) >= request.question_count:
                break
            distractors = [
                other_sentence
                for other_subject, other_sentence, other_chunk in facts
                if other_subject != subject and other_chunk.chunk_id != chunk.chunk_id
            ]
            # Deterministic but varied selection: stride through the pool.
            picked: list[str] = []
            for offset in range(len(distractors)):
                candidate = distractors[(position * 3 + offset) % len(distractors)]
                if candidate not in picked:
                    picked.append(candidate)
                if len(picked) == 3:
                    break
            if not picked:
                continue
            option_texts = [sentence, *picked]
            keys = ["a", "b", "c", "d"][: len(option_texts)]
            # Rotate the correct answer position so it is not always "a".
            rotation = position % len(option_texts)
            rotated = option_texts[-rotation:] + option_texts[:-rotation] if rotation else option_texts
            correct_index = rotated.index(sentence)
            questions.append(
                QuizQuestion(
                    id=f"q{len(questions) + 1}",
                    concept_tag=(chunk.concept_tags[0] if chunk.concept_tags else request.concept_tags[0] if request.concept_tags else "general"),
                    prompt=f"Which statement about {subject} matches the study material?",
                    options=[QuizOption(key=key, text=text) for key, text in zip(keys, rotated)],
                    correct_option=keys[correct_index],
                    explanation=f"Stated in {chunk.doc_title} § {chunk.section}.",
                    source_chunk_id=chunk.chunk_id,
                    source_doc=chunk.doc_title,
                )
            )
        return QuizDraft(questions=questions)

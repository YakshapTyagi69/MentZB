"""Markdown loading and chunking for the knowledge corpus.

Docs carry a tiny front-matter block (title/slug/tags) parsed here without a
YAML dependency. Chunks are heading-scoped and word-bounded with one sentence
of overlap, which keeps citations readable in Evaluator Mode.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

FRONT_MATTER_RE = re.compile(r"^---\n(.*?)\n---\n", re.DOTALL)
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9`])")

MAX_WORDS = 130
MIN_WORDS = 25


@dataclass
class Chunk:
    doc_slug: str
    doc_title: str
    section: str
    chunk_index: int
    content: str
    concept_tags: list[str] = field(default_factory=list)

    @property
    def token_estimate(self) -> int:
        # Deliberately a stated estimate, not a tokenizer: ~0.75 words/token.
        return int(len(self.content.split()) / 0.75)


@dataclass
class KnowledgeDoc:
    slug: str
    title: str
    tags: list[str]
    body: str


def parse_front_matter(text: str, fallback_slug: str) -> KnowledgeDoc:
    match = FRONT_MATTER_RE.match(text)
    meta: dict[str, str] = {}
    body = text
    if match:
        for line in match.group(1).splitlines():
            if ":" not in line:
                continue
            key, _, value = line.partition(":")
            meta[key.strip().lower()] = value.strip()
        body = text[match.end() :]
    tags = [t.strip() for t in meta.get("tags", "").split(",") if t.strip()]
    return KnowledgeDoc(
        slug=meta.get("slug", fallback_slug),
        title=meta.get("title", fallback_slug.replace("-", " ").title()),
        tags=tags,
        body=body.strip(),
    )


def _split_sections(body: str) -> list[tuple[str, str]]:
    sections: list[tuple[str, str]] = []
    current_heading = "Overview"
    buffer: list[str] = []
    for line in body.splitlines():
        if line.startswith("#"):
            if buffer:
                sections.append((current_heading, "\n".join(buffer).strip()))
                buffer = []
            current_heading = line.lstrip("#").strip() or current_heading
        else:
            buffer.append(line)
    if buffer:
        sections.append((current_heading, "\n".join(buffer).strip()))
    return [(heading, text) for heading, text in sections if text]


def _pack_sentences(sentences: list[str]) -> list[str]:
    packed: list[str] = []
    current: list[str] = []
    count = 0
    for sentence in sentences:
        words = len(sentence.split())
        if current and count + words > MAX_WORDS:
            packed.append(" ".join(current).strip())
            current = [current[-1]] if len(current) > 1 else []
            count = sum(len(s.split()) for s in current)
        current.append(sentence)
        count += words
    if current:
        tail = " ".join(current).strip()
        if packed and len(tail.split()) < MIN_WORDS:
            packed[-1] = f"{packed[-1]} {tail}".strip()
        else:
            packed.append(tail)
    return [p for p in packed if p]


def chunk_document(doc: KnowledgeDoc) -> list[Chunk]:
    chunks: list[Chunk] = []
    index = 0
    for heading, text in _split_sections(doc.body):
        normalised = " ".join(text.split())
        sentences = [s.strip() for s in SENTENCE_RE.split(normalised) if s.strip()]
        for piece in _pack_sentences(sentences):
            chunks.append(
                Chunk(
                    doc_slug=doc.slug,
                    doc_title=doc.title,
                    section=heading,
                    chunk_index=index,
                    content=piece,
                    concept_tags=list(doc.tags),
                )
            )
            index += 1
    return chunks


def load_corpus(knowledge_dir: Path) -> list[Chunk]:
    chunks: list[Chunk] = []
    for path in sorted(knowledge_dir.glob("*.md")):
        doc = parse_front_matter(path.read_text(encoding="utf-8"), path.stem)
        chunks.extend(chunk_document(doc))
    return chunks

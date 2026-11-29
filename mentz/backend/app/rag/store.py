"""pgvector-backed corpus store: ingestion and top-k cosine retrieval."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.cache import get_cache
from app.llm_types import RetrievedChunkRef
from app.models import RetrievedChunk
from app.providers.base import EmbeddingProvider
from app.rag.chunker import load_corpus


def corpus_count(db: Session, embedding_model: str) -> int:
    return int(
        db.execute(
            select(func.count())
            .select_from(RetrievedChunk)
            .where(RetrievedChunk.embedding_model == embedding_model)
        ).scalar_one()
    )


def ingest_corpus(
    db: Session,
    knowledge_dir: Path,
    embeddings: EmbeddingProvider,
    replace: bool = False,
) -> int:
    """Embed every markdown doc in `knowledge_dir` into pgvector.

    Rows are namespaced by embedding model, so switching providers never mixes
    vector spaces; it just needs a re-ingest for the new model.
    """
    if replace:
        db.execute(
            delete(RetrievedChunk).where(RetrievedChunk.embedding_model == embeddings.name)
        )
        db.commit()
    elif corpus_count(db, embeddings.name) > 0:
        return 0

    chunks = load_corpus(knowledge_dir)
    if not chunks:
        return 0

    vectors = embeddings.embed_documents([chunk.content for chunk in chunks])
    for chunk, vector in zip(chunks, vectors):
        db.add(
            RetrievedChunk(
                doc_slug=chunk.doc_slug,
                doc_title=chunk.doc_title,
                section=chunk.section,
                chunk_index=chunk.chunk_index,
                content=chunk.content,
                concept_tags=chunk.concept_tags,
                token_estimate=chunk.token_estimate,
                embedding_model=embeddings.name,
                embedding=vector,
            )
        )
    db.commit()
    return len(chunks)


def retrieve(
    db: Session,
    query: str,
    embeddings: EmbeddingProvider,
    top_k: int = 3,
    concept_tags: list[str] | None = None,
) -> tuple[list[RetrievedChunkRef], dict]:
    """Return top-k chunks plus retrieval telemetry for Evaluator Mode."""
    cache = get_cache()
    cache_key = f"emb:{embeddings.name}:{hash(query)}"
    cached_vector = cache.get(cache_key)
    if cached_vector is None:
        vector = embeddings.embed_query(query)
        cache.set(cache_key, vector, ttl_seconds=1800)
        embedding_cache_hit = False
    else:
        vector = cached_vector
        embedding_cache_hit = True

    candidates = corpus_count(db, embeddings.name)
    distance = RetrievedChunk.embedding.cosine_distance(vector)
    statement = (
        select(RetrievedChunk, distance.label("distance"))
        .where(RetrievedChunk.embedding_model == embeddings.name)
        .order_by(distance)
        .limit(top_k)
    )
    rows = db.execute(statement).all()

    refs = [
        RetrievedChunkRef(
            chunk_id=str(row.RetrievedChunk.id),
            doc_slug=row.RetrievedChunk.doc_slug,
            doc_title=row.RetrievedChunk.doc_title,
            section=row.RetrievedChunk.section,
            chunk_index=row.RetrievedChunk.chunk_index,
            content=row.RetrievedChunk.content,
            similarity=round(1.0 - float(row.distance), 6),
            concept_tags=list(row.RetrievedChunk.concept_tags or []),
        )
        for row in rows
    ]

    telemetry = {
        "embedding_model": embeddings.name,
        "embedding_dim": embeddings.dim,
        "embedding_cache_hit": embedding_cache_hit,
        "cache_backend": cache.backend,
        "candidate_chunks": candidates,
        "top_k": top_k,
        "filter_concept_tags": concept_tags or [],
        "returned": len(refs),
    }
    return refs, telemetry


def retrieve_for_tags(
    db: Session,
    concept_tags: list[str],
    embeddings: EmbeddingProvider,
    limit: int = 6,
) -> list[RetrievedChunkRef]:
    """Chunk lookup used by the assessment engine: tag-filtered, not similarity."""
    statement = select(RetrievedChunk).where(
        RetrievedChunk.embedding_model == embeddings.name
    )
    rows = db.execute(statement).scalars().all()
    wanted = set(concept_tags)
    matched = [row for row in rows if wanted & set(row.concept_tags or [])] or list(rows)
    matched.sort(key=lambda row: (row.doc_slug, row.chunk_index))
    return [
        RetrievedChunkRef(
            chunk_id=str(row.id),
            doc_slug=row.doc_slug,
            doc_title=row.doc_title,
            section=row.section,
            chunk_index=row.chunk_index,
            content=row.content,
            similarity=1.0,
            concept_tags=list(row.concept_tags or []),
        )
        for row in matched[:limit]
    ]

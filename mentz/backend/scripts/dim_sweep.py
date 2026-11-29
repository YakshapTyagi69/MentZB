"""One-off: pick the hashed-embedder width with the best ranking accuracy."""

from __future__ import annotations

import sys
import types
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_ROOT))

try:
    import pydantic_settings  # noqa: F401
except ModuleNotFoundError:
    from pydantic import BaseModel

    stub = types.ModuleType("pydantic_settings")

    class _BaseSettings(BaseModel):
        model_config = {"extra": "ignore"}

    stub.BaseSettings = _BaseSettings
    stub.SettingsConfigDict = lambda **kwargs: {"extra": "ignore"}
    sys.modules["pydantic_settings"] = stub

from app.config import KNOWLEDGE_DIR  # noqa: E402
from app.providers.local import HashingEmbeddingProvider  # noqa: E402
from app.rag.chunker import load_corpus  # noqa: E402

PROBES = [
    ("what is an inner join", "sql-joins"),
    ("how do I stage and commit changes", "git-basics"),
    ("which status code means created", "rest-api-fundamentals"),
    ("explain big o notation", "data-structures"),
    ("how does try except work", "python-basics"),
    ("what is a self join", "sql-joins"),
    ("how do I resolve merge conflicts", "git-basics"),
    ("list vs tuple", "python-basics"),
    ("bfs vs dfs traversal", "data-structures"),
    ("when should I use PATCH", "rest-api-fundamentals"),
]


def cosine(a, b):
    return sum(x * y for x, y in zip(a, b))


def main() -> int:
    chunks = load_corpus(KNOWLEDGE_DIR)
    for dim in (768, 1024, 1280, 1536, 1792, 1920, 1998):
        provider = HashingEmbeddingProvider(dim=dim)
        vectors = provider.embed_documents([c.content for c in chunks])
        hits = 0
        misses = []
        for query, expected in PROBES:
            qv = provider.embed_query(query)
            top = max(zip(chunks, vectors), key=lambda p: cosine(qv, p[1]))[0]
            if top.doc_slug == expected:
                hits += 1
            else:
                misses.append((query, top.doc_slug))
        print(f"dim={dim}: {hits}/{len(PROBES)}  misses={misses}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

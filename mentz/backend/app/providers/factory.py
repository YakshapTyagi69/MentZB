"""Mode-driven provider selection.

Deliberately two small functions rather than a plugin registry: there are two
implementations of each interface, and a dict lookup would add indirection
without adding capability.
"""

from __future__ import annotations

from functools import lru_cache

from app.config import DATA_DIR, Settings, get_settings
from app.providers.base import EmbeddingProvider, LLMProvider
from app.providers.local import HashingEmbeddingProvider, LocalCorpusLLM


def _build_embeddings(settings: Settings) -> EmbeddingProvider:
    if settings.embedding_provider == "local":
        return HashingEmbeddingProvider(dim=settings.embedding_dim)
    from app.providers.remote import OpenAICompatibleEmbeddings

    return OpenAICompatibleEmbeddings(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key or "",
        model=settings.embedding_model,
        dim=settings.embedding_dim,
    )


def _build_llm(settings: Settings) -> LLMProvider:
    if settings.llm_provider == "local":
        return LocalCorpusLLM(curriculum_path=DATA_DIR / "curriculum.json")
    from app.providers.remote import OpenAICompatibleLLM

    return OpenAICompatibleLLM(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key or "",
        model=settings.llm_model,
    )


@lru_cache(maxsize=1)
def get_embedding_provider() -> EmbeddingProvider:
    return _build_embeddings(get_settings())


@lru_cache(maxsize=1)
def get_llm_provider() -> LLMProvider:
    return _build_llm(get_settings())

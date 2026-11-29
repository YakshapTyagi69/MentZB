"""Runtime configuration for MentZ.

Mode selection happens here and nowhere else. Every other module asks the
settings object which provider implementations to construct; no module reads
environment variables directly.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = BACKEND_ROOT / "data"
KNOWLEDGE_DIR = DATA_DIR / "knowledge"
CURRICULUM_PATH = DATA_DIR / "curriculum.json"
CATALOG_PATH = DATA_DIR / "resources.json"

# The demo embedder is a deterministic hashed bag-of-ngrams vectorizer, not a
# neural sentence-transformer (it is NOT MiniLM and makes no such claim).
# Because hashing collisions are the only source of ranking error here, the
# dimension was tuned empirically against the 10-query relevance set in
# scripts/dim_sweep.py:
#   768 -> 9/10, 1024 -> 10/10, 1280 -> 8/10, 1536 -> 10/10,
#   1792 -> 9/10, 1920 -> 8/10, 1998 -> 8/10.
# 1536 is chosen over 1024 because it scores the same, keeps more headroom
# against collisions, matches the real-mode embedding width
# (text-embedding-3-small), and stays under pgvector's 2000-dimension limit
# for ivfflat indexes. Switching modes still requires a re-embed, since the
# two vector spaces are unrelated.
LOCAL_EMBEDDING_NAME = "local-hashing-v1"
LOCAL_EMBEDDING_DIM = 1536
LOCAL_LLM_NAME = "local-corpus-v1"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    mentz_mode: Literal["demo", "real"] = "demo"

    database_url: str = "postgresql+psycopg://mentz:mentz@localhost:5433/mentz"
    redis_url: str | None = None

    jwt_secret: str = "dev-only-change-me"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 1440

    retrieval_top_k: int = 3
    default_question_count: int = Field(default=4, ge=1, le=10)
    chat_buffer_size: int = Field(default=6, ge=4, le=6)

    llm_provider: Literal["local", "openai"] = "local"
    embedding_provider: Literal["local", "openai"] = "local"
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: str | None = None
    llm_model: str = "gpt-4o-mini"
    embedding_model: str = "text-embedding-3-small"
    embedding_dim: int = LOCAL_EMBEDDING_DIM

    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    @model_validator(mode="after")
    def _resolve_mode(self) -> "Settings":
        if self.mentz_mode == "demo":
            # Demo Mode is credential-free by construction: remote provider
            # implementations are never selected, whatever else is in .env.
            object.__setattr__(self, "llm_provider", "local")
            object.__setattr__(self, "embedding_provider", "local")
            object.__setattr__(self, "embedding_dim", LOCAL_EMBEDDING_DIM)
            return self

        if self.llm_provider != "local" and not self.llm_api_key:
            raise ValueError(
                "MENTZ_MODE=real requires LLM_API_KEY for a non-local llm_provider"
            )
        if self.embedding_provider != "local" and not self.llm_api_key:
            raise ValueError(
                "MENTZ_MODE=real requires LLM_API_KEY for a non-local embedding_provider"
            )
        if self.embedding_provider == "local":
            object.__setattr__(self, "embedding_dim", LOCAL_EMBEDDING_DIM)
        return self

    @property
    def embedding_name(self) -> str:
        if self.embedding_provider == "local":
            return LOCAL_EMBEDDING_NAME
        return self.embedding_model

    @property
    def llm_name(self) -> str:
        if self.llm_provider == "local":
            return LOCAL_LLM_NAME
        return self.llm_model


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()

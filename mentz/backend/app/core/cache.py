"""Small cache abstraction.

Redis is in the synopsis and earns its place for resource-lookup and query
embedding caching. It is not a hard dependency: when REDIS_URL is unset (or
Redis is unreachable) we fall back to an in-process TTL dict so the demo still
runs, and the active backend name is reported in the pipeline trace.
"""

from __future__ import annotations

import json
import threading
import time
from typing import Any

from app.config import get_settings


class Cache:
    backend: str = "none"

    def get(self, key: str) -> Any | None:  # pragma: no cover - interface
        raise NotImplementedError

    def set(self, key: str, value: Any, ttl_seconds: int = 3600) -> None:  # pragma: no cover
        raise NotImplementedError


class InMemoryCache(Cache):
    backend = "memory"

    def __init__(self) -> None:
        self._store: dict[str, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> Any | None:
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            expires_at, value = entry
            if expires_at < time.time():
                self._store.pop(key, None)
                return None
            return value

    def set(self, key: str, value: Any, ttl_seconds: int = 3600) -> None:
        with self._lock:
            self._store[key] = (time.time() + ttl_seconds, value)


class RedisCache(Cache):
    backend = "redis"

    def __init__(self, url: str) -> None:
        import redis  # imported lazily so the package is optional at runtime

        self._client = redis.Redis.from_url(url, decode_responses=True)
        self._client.ping()

    def get(self, key: str) -> Any | None:
        raw = self._client.get(key)
        if raw is None:
            return None
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return None

    def set(self, key: str, value: Any, ttl_seconds: int = 3600) -> None:
        self._client.setex(key, ttl_seconds, json.dumps(value))


_cache: Cache | None = None


def get_cache() -> Cache:
    global _cache
    if _cache is not None:
        return _cache
    settings = get_settings()
    if settings.redis_url:
        try:
            _cache = RedisCache(settings.redis_url)
            return _cache
        except Exception:
            _cache = InMemoryCache()
            return _cache
    _cache = InMemoryCache()
    return _cache

"""Pipeline telemetry.

Evaluator Mode is only credible if the trace is produced by the code that
actually ran, so stages are recorded as they execute and carry real timings
and real values. Nothing here is synthesised after the fact.
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Iterator


@dataclass
class Stage:
    name: str
    detail: dict = field(default_factory=dict)
    duration_ms: int = 0
    status: str = "ok"

    def update(self, **values: object) -> None:
        self.detail.update(values)

    def as_dict(self) -> dict:
        return {
            "name": self.name,
            "duration_ms": self.duration_ms,
            "status": self.status,
            "detail": self.detail,
        }


class TraceRecorder:
    def __init__(self, mode: str, llm_provider: str, embedding_provider: str) -> None:
        self.mode = mode
        self.llm_provider = llm_provider
        self.embedding_provider = embedding_provider
        self._stages: list[Stage] = []
        self._start = time.perf_counter()

    @contextmanager
    def stage(self, name: str, **detail: object) -> Iterator[Stage]:
        entry = Stage(name=name, detail=dict(detail))
        started = time.perf_counter()
        self._stages.append(entry)
        try:
            yield entry
        except Exception as exc:
            entry.status = "error"
            entry.update(error=f"{type(exc).__name__}: {exc}")
            entry.duration_ms = int((time.perf_counter() - started) * 1000)
            raise
        entry.duration_ms = int((time.perf_counter() - started) * 1000)

    def elapsed_ms(self) -> int:
        return int((time.perf_counter() - self._start) * 1000)

    def as_payload(self) -> dict:
        return {
            "mode": self.mode,
            "llm_provider": self.llm_provider,
            "embedding_provider": self.embedding_provider,
            "total_ms": self.elapsed_ms(),
            "stages": [stage.as_dict() for stage in self._stages],
        }

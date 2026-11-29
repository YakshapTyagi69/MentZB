"""Uniform error envelope so the frontend can render error states predictably."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class MentzError(Exception):
    """Domain error with an HTTP status and a stable machine-readable code."""

    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


class NotFoundError(MentzError):
    def __init__(self, message: str) -> None:
        super().__init__("not_found", message, status_code=404)


class AuthorizationError(MentzError):
    """The row exists but belongs to a different learner."""

    def __init__(self, message: str) -> None:
        super().__init__("forbidden", message, status_code=403)


class CorpusEmptyError(MentzError):
    def __init__(self) -> None:
        super().__init__(
            "corpus_empty",
            "The knowledge corpus has no embeddings for the active model. "
            "Run: python -m app.seed --reembed",
            status_code=503,
        )


class AssessmentUnavailableError(MentzError):
    def __init__(self, message: str) -> None:
        super().__init__("assessment_unavailable", message, status_code=409)


def _envelope(code: str, message: str, details: object | None = None) -> dict:
    payload: dict = {"error": {"code": code, "message": message}}
    if details is not None:
        payload["error"]["details"] = details
    return payload


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(MentzError)
    async def _mentz_error(_: Request, exc: MentzError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code, content=_envelope(exc.code, exc.message)
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_envelope("http_error", str(exc.detail)),
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=_envelope("validation_error", "Request failed validation", exc.errors()),
        )

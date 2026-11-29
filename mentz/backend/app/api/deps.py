"""Shared FastAPI dependencies.

Authentication lives in `app.core.security`; this module re-exports it so the
routers have a single import surface for request-scoped dependencies.
"""

from __future__ import annotations

from app.core.security import current_user
from app.db import get_db

__all__ = ["current_user", "get_db"]

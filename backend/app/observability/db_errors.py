"""Database outage -> 503 (backend only).

Kept out of errors.py, which is a synced copy of packages/campus_obs/errors.py
shared with the AI worker: the worker has no database and no SQLAlchemy.
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from app.observability.errors import _error_response, _request_id, _unhandled_exception_handler

logger = logging.getLogger("campus.error")


def _is_database_outage(exc: DBAPIError) -> bool:
    """True when the database could not be reached or dropped the connection.

    Other operational errors (deadlock, missing table, ...) are real faults and
    stay a 500.
    """
    if exc.connection_invalidated:
        return True
    if not isinstance(exc, OperationalError):
        return False
    orig = exc.orig
    if type(orig).__module__.split(".")[0] != "psycopg":
        return False
    state = getattr(orig, "sqlstate", None)
    # No SQLSTATE = libpq never got an answer; 08xxx connection exceptions;
    # 57P0x the server is shutting down or starting up.
    return state is None or state.startswith(("08", "57P0"))


async def _database_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """503 + Retry-After while the database is unreachable; otherwise the usual 500."""
    if isinstance(exc, DBAPIError) and not _is_database_outage(exc):
        return await _unhandled_exception_handler(request, exc)
    logger.error("database unavailable: %s", type(exc).__name__)
    response = _error_response(
        status_code=503,
        detail="The service is temporarily unavailable. Please try again in a moment.",
        request_id=_request_id(request),
        error_type="service_unavailable",
    )
    response.headers["Retry-After"] = "10"
    return response


def register_database_exception_handlers(app: FastAPI) -> None:
    """More specific than the catch-all in errors.py, so these win."""
    app.add_exception_handler(DBAPIError, _database_exception_handler)
    app.add_exception_handler(PoolTimeoutError, _database_exception_handler)

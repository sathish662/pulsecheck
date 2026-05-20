"""
app/main.py — FastAPI application entry point.

Task 6.1 implements LoggingMiddleware and logging configuration.
Task 6.2 adds FastAPI app instantiation, router registration, and uvicorn startup.
"""

import logging
import uuid
from contextvars import ContextVar
from datetime import datetime, timezone

import uvicorn
from fastapi import FastAPI
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.types import ASGIApp

from app.config import get_settings
from app.health import router as health_router

# ---------------------------------------------------------------------------
# Per-request correlation ID stored in a ContextVar so it is accessible
# anywhere in the call stack without passing it explicitly.
# ---------------------------------------------------------------------------
request_id_var: ContextVar[str] = ContextVar("request_id", default="")


# ---------------------------------------------------------------------------
# Custom log formatter — produces:
#   2024-01-15T12:00:00Z INFO  [req_id=<uuid>] <message>
# ---------------------------------------------------------------------------
class _StructuredFormatter(logging.Formatter):
    """Format log records as structured text with UTC timestamp and request ID."""

    def format(self, record: logging.LogRecord) -> str:
        utc_ts = datetime.now(tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        level = record.levelname
        req_id = request_id_var.get("")
        req_id_part = f"[req_id={req_id}] " if req_id else ""
        message = record.getMessage()
        return f"{utc_ts} {level} {req_id_part}{message}"


# ---------------------------------------------------------------------------
# Logging configuration — called once at module import time.
# Respects settings.log_level; falls back to INFO with a WARNING if the
# configured level is unrecognised (Requirement 5.6).
# ---------------------------------------------------------------------------
def _configure_logging() -> None:
    settings = get_settings()

    valid_levels = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
    raw_level = settings.log_level.upper() if settings.log_level else "INFO"

    if raw_level not in valid_levels:
        # Fall back to INFO and emit a warning (Req 5.6).
        numeric_level = logging.INFO
        fallback_warning = True
    else:
        numeric_level = getattr(logging, raw_level, logging.INFO)
        fallback_warning = False

    handler = logging.StreamHandler()
    handler.setFormatter(_StructuredFormatter())

    root_logger = logging.getLogger()
    # Remove any pre-existing handlers to avoid duplicate output.
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(numeric_level)

    if fallback_warning:
        logging.warning(
            "Unrecognised LOG_LEVEL '%s'; defaulting to INFO.", settings.log_level
        )


_configure_logging()

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# LoggingMiddleware — generates a UUID4 request ID and emits one INFO log
# entry per request after the response has been sent (Req 5.1, 5.4).
# ---------------------------------------------------------------------------
class LoggingMiddleware(BaseHTTPMiddleware):
    """ASGI middleware that assigns a per-request UUID4 correlation ID and
    emits a structured INFO log entry once the response is dispatched."""

    def __init__(self, app: ASGIApp) -> None:
        super().__init__(app)

    async def dispatch(self, request: Request, call_next):  # type: ignore[override]
        req_id = str(uuid.uuid4())
        token = request_id_var.set(req_id)
        try:
            response = await call_next(request)

            # Emit the structured INFO log entry after the response is sent
            # but while the request ID is still set in the ContextVar (Req 5.1).
            logger.info(
                "%s %s %d",
                request.method,
                request.url.path,
                response.status_code,
            )

            return response
        finally:
            # Reset the ContextVar to avoid leaking the ID into subsequent
            # requests handled by the same thread/task.
            request_id_var.reset(token)


# ---------------------------------------------------------------------------
# FastAPI application (Req 1.1, 5.1, 5.4)
# ---------------------------------------------------------------------------

app = FastAPI(title="PulseCheck")

# Register the health router — exposes GET /health (Req 1.1).
app.include_router(health_router)

# Attach logging middleware — emits structured per-request log entries (Req 5.1, 5.4).
app.add_middleware(LoggingMiddleware)


# ---------------------------------------------------------------------------
# Entry point — start Uvicorn when the module is run directly.
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    settings = get_settings()
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=settings.port,
        log_config=None,  # Disable Uvicorn's default logging; we manage our own.
    )

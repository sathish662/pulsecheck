"""
app/health.py — Health Router, System_Checker, External_Checker

This module contains:
  - ChecksModel:            Pydantic model for the checks object (added by task 4.1)
  - HealthResponse:         Pydantic model for the health response (added by task 4.1)
  - ErrorResponse:          Pydantic model for error responses (added by task 4.1)
  - collect_system_metrics: System_Checker (added by task 3.1)
  - check_external_url:     External_Checker (added by task 3.3)
  - GET /health route:      Health Router (added by task 4.2)
"""

import logging
from datetime import datetime, timezone
from typing import Literal, Optional
from urllib.parse import urlparse

import httpx
import psutil
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.config import Settings, get_settings


# ---------------------------------------------------------------------------
# Pydantic models (Req 1.2, 1.3, 1.4, 2.2, 3.2)
# ---------------------------------------------------------------------------

class ChecksModel(BaseModel):
    """Represents the individual health checks included in a HealthResponse."""

    cpu_percent: float
    memory_percent: float
    external_reachable: Optional[bool] = None


class HealthResponse(BaseModel):
    """Top-level response body returned by GET /health."""

    status: Literal["healthy", "degraded"]
    timestamp: str          # ISO 8601 UTC, e.g. "2024-01-15T12:00:00Z"
    service: str            # always "PulseCheck"
    checks: ChecksModel


class ErrorResponse(BaseModel):
    """Response body returned when an unhandled exception occurs (HTTP 500)."""

    error: str              # non-empty description of the failure


logger = logging.getLogger(__name__)


def collect_system_metrics(settings: Settings) -> dict:
    """Collect CPU and memory utilization and compare against configured thresholds.

    Calls ``psutil.cpu_percent(interval=None)`` and
    ``psutil.virtual_memory().percent``, then compares each value against the
    corresponding threshold in *settings*.

    On a ``psutil`` exception the affected metric is set to ``None`` and
    ``checks_passed`` is set to ``False``.

    Args:
        settings: Application settings providing ``cpu_threshold`` and
                  ``memory_threshold``.

    Returns:
        A dict with keys:
            ``cpu_percent``    (float | None) – current CPU utilization.
            ``memory_percent`` (float | None) – current memory utilization.
            ``checks_passed``  (bool)         – ``False`` if any metric exceeds
                                               its threshold or if psutil raises.
    """
    checks_passed = True
    cpu_percent = None
    memory_percent = None

    # --- CPU (Req 2.1, 2.3, 2.6) ---
    try:
        cpu_percent = psutil.cpu_percent(interval=None)
        if cpu_percent > settings.cpu_threshold:
            checks_passed = False
    except Exception:
        checks_passed = False

    # --- Memory (Req 2.1, 2.4, 2.6) ---
    try:
        memory_percent = psutil.virtual_memory().percent
        if memory_percent > settings.memory_threshold:
            checks_passed = False
    except Exception:
        checks_passed = False

    return {
        "cpu_percent": cpu_percent,
        "memory_percent": memory_percent,
        "checks_passed": checks_passed,
    }


async def check_external_url(url: str, timeout: int) -> bool:
    """Return True if *url* responds with a 2xx status within *timeout* seconds.

    Validates that the URL scheme is ``http`` or ``https`` before making any
    network call.  Returns ``False`` immediately for malformed or non-HTTP(S)
    URLs without touching the network.

    Args:
        url:     The URL to probe.
        timeout: Maximum seconds to wait for a response.

    Returns:
        ``True``  — HTTP 2xx response received within the timeout.
        ``False`` — malformed URL, non-2xx response, timeout, or connection
                    error.
    """
    # --- URL validation (Req 3.6) -------------------------------------------
    try:
        parsed = urlparse(url)
    except Exception:
        logger.debug("External check %s -> malformed URL (parse error)", url)
        return False

    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        logger.debug(
            "External check %s -> malformed URL (scheme=%r)", url, parsed.scheme
        )
        return False

    # --- Network call (Req 3.1, 3.2, 3.3, 3.4) --------------------------------
    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(url, timeout=timeout)

        if response.is_success:  # 2xx
            logger.debug("External check %s -> reachable", url)
            return True

        logger.debug(
            "External check %s -> unreachable (status %d)",
            url,
            response.status_code,
        )
        return False

    except httpx.TimeoutException:
        logger.debug("External check %s -> unreachable (timeout)", url)
        return False

    except httpx.RequestError as exc:
        logger.debug("External check %s -> unreachable (%s)", url, exc)
        return False


# ---------------------------------------------------------------------------
# Health Router (Req 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 2.5, 3.2, 3.5)
# ---------------------------------------------------------------------------

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
async def health_check(
    settings: Settings = Depends(get_settings),
) -> HealthResponse:
    """Return the current health status of the PulseCheck service.

    Collects system metrics (CPU and memory) and, when ``EXTERNAL_CHECK_URL``
    is configured, checks the reachability of that URL.  Determines overall
    ``status`` as ``"healthy"`` when all checks pass or ``"degraded"``
    otherwise.

    Returns:
        HealthResponse with status, timestamp, service name, and checks.

    Raises:
        JSONResponse (HTTP 500): On any unhandled exception.
    """
    try:
        # --- System metrics (Req 2.1, 2.3, 2.4, 2.5, 2.6) ------------------
        metrics = collect_system_metrics(settings)
        all_checks_passed: bool = metrics["checks_passed"]

        # --- External check (Req 3.1, 3.2, 3.4, 3.5) -----------------------
        external_reachable: Optional[bool] = None
        if settings.external_check_url is not None:
            external_reachable = await check_external_url(
                settings.external_check_url,
                settings.external_check_timeout,
            )
            if not external_reachable:
                all_checks_passed = False

        # --- Determine overall status (Req 1.5, 1.6, 2.5) ------------------
        status: Literal["healthy", "degraded"] = (
            "healthy" if all_checks_passed else "degraded"
        )

        # --- Build response (Req 1.2, 1.3, 1.4, 3.2, 3.5) ------------------
        checks = ChecksModel(
            cpu_percent=(
                metrics["cpu_percent"] if metrics["cpu_percent"] is not None else 0.0
            ),
            memory_percent=(
                metrics["memory_percent"] if metrics["memory_percent"] is not None else 0.0
            ),
            external_reachable=external_reachable,  # None → omitted by Pydantic
        )

        return HealthResponse(
            status=status,
            timestamp=datetime.now(tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            service="PulseCheck",
            checks=checks,
        )

    except Exception as exc:  # noqa: BLE001
        logger.error("Exception: %s: %s", type(exc).__name__, exc)
        return JSONResponse(
            status_code=500,
            content=ErrorResponse(error=f"Internal server error: {exc}").model_dump(),
        )

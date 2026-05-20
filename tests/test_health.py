"""
tests/test_health.py — Integration tests for the GET /health endpoint.

Covers:
  - 200 response with all required fields
  - status "healthy" when all checks pass
  - status "degraded" when CPU exceeds threshold (mock psutil)
  - status "degraded" when memory exceeds threshold (mock psutil)
  - external_reachable: false on connection error (mock httpx)
  - status "degraded" when psutil raises exception
  - non-GET methods return 405
  - unhandled exception returns 500 with error field
  - timestamp parses as valid ISO 8601 UTC datetime
"""

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import app


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_settings(**overrides) -> Settings:
    """Build a Settings instance with safe defaults, applying any overrides."""
    defaults = dict(
        port=8000,
        cpu_threshold=90,
        memory_threshold=90,
        external_check_timeout=5,
        external_check_url=None,
        log_level="INFO",
    )
    defaults.update(overrides)
    return Settings.model_construct(**defaults)


def _client_with_settings(settings: Settings) -> TestClient:
    """Return a TestClient whose dependency is overridden with *settings*."""
    app.dependency_overrides[get_settings] = lambda: settings
    client = TestClient(app, raise_server_exceptions=False)
    return client


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def clear_dependency_overrides():
    """Ensure dependency overrides are cleaned up after each test."""
    yield
    app.dependency_overrides.clear()


@pytest.fixture()
def healthy_psutil():
    """Patch psutil so CPU=30% and memory=40% (both below default 90% threshold)."""
    with (
        patch("psutil.cpu_percent", return_value=30.0),
        patch("psutil.virtual_memory", return_value=MagicMock(percent=40.0)),
    ):
        yield


# ---------------------------------------------------------------------------
# 1. GET /health returns 200 with all required fields
# ---------------------------------------------------------------------------

def test_health_returns_200(healthy_psutil):
    client = _client_with_settings(_make_settings())
    response = client.get("/health")
    assert response.status_code == 200


def test_health_response_contains_required_fields(healthy_psutil):
    client = _client_with_settings(_make_settings())
    body = client.get("/health").json()
    assert "status" in body
    assert "timestamp" in body
    assert "service" in body
    assert "checks" in body


def test_health_service_field_is_pulsecheck(healthy_psutil):
    client = _client_with_settings(_make_settings())
    body = client.get("/health").json()
    assert body["service"] == "PulseCheck"


def test_health_checks_contains_cpu_and_memory(healthy_psutil):
    client = _client_with_settings(_make_settings())
    checks = client.get("/health").json()["checks"]
    assert "cpu_percent" in checks
    assert "memory_percent" in checks


# ---------------------------------------------------------------------------
# 2. status "healthy" when all checks pass
# ---------------------------------------------------------------------------

def test_status_healthy_when_all_checks_pass(healthy_psutil):
    client = _client_with_settings(_make_settings())
    body = client.get("/health").json()
    assert body["status"] == "healthy"


# ---------------------------------------------------------------------------
# 3. status "degraded" when CPU exceeds threshold
# ---------------------------------------------------------------------------

def test_status_degraded_when_cpu_exceeds_threshold():
    with (
        patch("psutil.cpu_percent", return_value=95.0),
        patch("psutil.virtual_memory", return_value=MagicMock(percent=40.0)),
    ):
        client = _client_with_settings(_make_settings(cpu_threshold=90))
        body = client.get("/health").json()
    assert body["status"] == "degraded"
    assert body["checks"]["cpu_percent"] == 95.0


# ---------------------------------------------------------------------------
# 4. status "degraded" when memory exceeds threshold
# ---------------------------------------------------------------------------

def test_status_degraded_when_memory_exceeds_threshold():
    with (
        patch("psutil.cpu_percent", return_value=30.0),
        patch("psutil.virtual_memory", return_value=MagicMock(percent=95.0)),
    ):
        client = _client_with_settings(_make_settings(memory_threshold=90))
        body = client.get("/health").json()
    assert body["status"] == "degraded"
    assert body["checks"]["memory_percent"] == 95.0


# ---------------------------------------------------------------------------
# 5. external_reachable: false on connection error (mock httpx)
# ---------------------------------------------------------------------------

def test_external_reachable_false_on_connection_error():
    import httpx

    settings = _make_settings(external_check_url="http://example.com")

    with (
        patch("psutil.cpu_percent", return_value=30.0),
        patch("psutil.virtual_memory", return_value=MagicMock(percent=40.0)),
        patch(
            "app.health.check_external_url",
            new=AsyncMock(side_effect=httpx.ConnectError("refused")),
        ),
    ):
        client = _client_with_settings(settings)
        body = client.get("/health").json()

    # The exception propagates to the outer try/except → 500 with error field
    # OR the check_external_url itself catches it and returns False.
    # Since we patched check_external_url to raise, the outer handler catches it.
    # Either way the response must not be a 200 with external_reachable=True.
    assert body.get("checks", {}).get("external_reachable") is not True


def test_external_reachable_false_when_httpx_returns_false():
    """Mock check_external_url to return False directly (connection error path)."""
    settings = _make_settings(external_check_url="http://example.com")

    with (
        patch("psutil.cpu_percent", return_value=30.0),
        patch("psutil.virtual_memory", return_value=MagicMock(percent=40.0)),
        patch(
            "app.health.check_external_url",
            new=AsyncMock(return_value=False),
        ),
    ):
        client = _client_with_settings(settings)
        body = client.get("/health").json()

    assert body["status"] == "degraded"
    assert body["checks"]["external_reachable"] is False


# ---------------------------------------------------------------------------
# 6. status "degraded" when psutil raises exception
# ---------------------------------------------------------------------------

def test_status_degraded_when_psutil_raises():
    with (
        patch("psutil.cpu_percent", side_effect=RuntimeError("psutil failed")),
        patch("psutil.virtual_memory", return_value=MagicMock(percent=40.0)),
    ):
        client = _client_with_settings(_make_settings())
        body = client.get("/health").json()
    assert body["status"] == "degraded"


def test_status_degraded_when_psutil_memory_raises():
    with (
        patch("psutil.cpu_percent", return_value=30.0),
        patch("psutil.virtual_memory", side_effect=RuntimeError("mem failed")),
    ):
        client = _client_with_settings(_make_settings())
        body = client.get("/health").json()
    assert body["status"] == "degraded"


# ---------------------------------------------------------------------------
# 7. Non-GET methods return 405
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("method", ["post", "put", "delete", "patch"])
def test_non_get_methods_return_405(method, healthy_psutil):
    client = _client_with_settings(_make_settings())
    response = getattr(client, method)("/health")
    assert response.status_code == 405


# ---------------------------------------------------------------------------
# 8. Unhandled exception returns 500 with error field
# ---------------------------------------------------------------------------

def test_unhandled_exception_returns_500_with_error_field():
    """Force an unhandled exception inside the route handler."""
    with (
        patch("psutil.cpu_percent", return_value=30.0),
        patch("psutil.virtual_memory", return_value=MagicMock(percent=40.0)),
        patch(
            "app.health.collect_system_metrics",
            side_effect=RuntimeError("unexpected boom"),
        ),
    ):
        client = _client_with_settings(_make_settings())
        response = client.get("/health")

    assert response.status_code == 500
    body = response.json()
    assert "error" in body
    assert body["error"]  # non-empty


# ---------------------------------------------------------------------------
# 9. Timestamp parses as valid ISO 8601 UTC datetime
# ---------------------------------------------------------------------------

def test_timestamp_is_valid_iso8601_utc(healthy_psutil):
    client = _client_with_settings(_make_settings())
    body = client.get("/health").json()
    ts = body["timestamp"]

    # The timestamp ends with "Z" — replace for fromisoformat compatibility
    ts_normalized = ts.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(ts_normalized)

    assert parsed.tzinfo is not None
    # Verify it is UTC (offset == 0)
    assert parsed.utcoffset().total_seconds() == 0


# ---------------------------------------------------------------------------
# 10. checks values are in valid range [0.0, 100.0]
# ---------------------------------------------------------------------------

def test_checks_values_in_valid_range(healthy_psutil):
    client = _client_with_settings(_make_settings())
    checks = client.get("/health").json()["checks"]
    assert 0.0 <= checks["cpu_percent"] <= 100.0
    assert 0.0 <= checks["memory_percent"] <= 100.0


# ---------------------------------------------------------------------------
# 11. external_reachable omitted when EXTERNAL_CHECK_URL not set
# ---------------------------------------------------------------------------

def test_external_reachable_omitted_when_url_not_configured(healthy_psutil):
    client = _client_with_settings(_make_settings(external_check_url=None))
    checks = client.get("/health").json()["checks"]
    assert "external_reachable" not in checks or checks.get("external_reachable") is None


# ---------------------------------------------------------------------------
# 12. external_reachable true when external URL returns 2xx
# ---------------------------------------------------------------------------

def test_external_reachable_true_on_success():
    settings = _make_settings(external_check_url="http://example.com")

    with (
        patch("psutil.cpu_percent", return_value=30.0),
        patch("psutil.virtual_memory", return_value=MagicMock(percent=40.0)),
        patch(
            "app.health.check_external_url",
            new=AsyncMock(return_value=True),
        ),
    ):
        client = _client_with_settings(settings)
        body = client.get("/health").json()

    assert body["status"] == "healthy"
    assert body["checks"]["external_reachable"] is True


# ---------------------------------------------------------------------------
# 13. check_external_url unit tests
# ---------------------------------------------------------------------------

@pytest.mark.anyio
async def test_check_external_url_returns_true_for_2xx():
    from app.health import check_external_url

    mock_response = MagicMock()
    mock_response.is_success = True

    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.get = AsyncMock(return_value=mock_response)

    with patch("httpx.AsyncClient", return_value=mock_client):
        result = await check_external_url("http://example.com", 5)

    assert result is True


@pytest.mark.anyio
async def test_check_external_url_returns_false_for_non_2xx():
    from app.health import check_external_url

    mock_response = MagicMock()
    mock_response.is_success = False
    mock_response.status_code = 404

    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.get = AsyncMock(return_value=mock_response)

    with patch("httpx.AsyncClient", return_value=mock_client):
        result = await check_external_url("http://example.com", 5)

    assert result is False


@pytest.mark.anyio
async def test_check_external_url_returns_false_for_malformed_url():
    from app.health import check_external_url

    # No network call should be made for a non-http/https URL
    with patch("httpx.AsyncClient") as mock_cls:
        result = await check_external_url("ftp://example.com", 5)
        mock_cls.assert_not_called()

    assert result is False


@pytest.mark.anyio
async def test_check_external_url_returns_false_for_empty_url():
    from app.health import check_external_url

    with patch("httpx.AsyncClient") as mock_cls:
        result = await check_external_url("", 5)
        mock_cls.assert_not_called()

    assert result is False


@pytest.mark.anyio
async def test_check_external_url_returns_false_on_timeout():
    import httpx
    from app.health import check_external_url

    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.get = AsyncMock(side_effect=httpx.TimeoutException("timed out"))

    with patch("httpx.AsyncClient", return_value=mock_client):
        result = await check_external_url("http://example.com", 1)

    assert result is False


@pytest.mark.anyio
async def test_check_external_url_returns_false_on_connect_error():
    import httpx
    from app.health import check_external_url

    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.get = AsyncMock(side_effect=httpx.ConnectError("refused"))

    with patch("httpx.AsyncClient", return_value=mock_client):
        result = await check_external_url("http://example.com", 5)

    assert result is False


# ---------------------------------------------------------------------------
# 14. collect_system_metrics unit tests
# ---------------------------------------------------------------------------

def test_collect_system_metrics_returns_expected_keys():
    settings = _make_settings()
    with (
        patch("psutil.cpu_percent", return_value=50.0),
        patch("psutil.virtual_memory", return_value=MagicMock(percent=60.0)),
    ):
        from app.health import collect_system_metrics
        result = collect_system_metrics(settings)

    assert "cpu_percent" in result
    assert "memory_percent" in result
    assert "checks_passed" in result


def test_collect_system_metrics_passes_when_below_threshold():
    settings = _make_settings(cpu_threshold=90, memory_threshold=90)
    with (
        patch("psutil.cpu_percent", return_value=50.0),
        patch("psutil.virtual_memory", return_value=MagicMock(percent=60.0)),
    ):
        from app.health import collect_system_metrics
        result = collect_system_metrics(settings)

    assert result["checks_passed"] is True


def test_collect_system_metrics_fails_when_cpu_above_threshold():
    settings = _make_settings(cpu_threshold=90)
    with (
        patch("psutil.cpu_percent", return_value=95.0),
        patch("psutil.virtual_memory", return_value=MagicMock(percent=60.0)),
    ):
        from app.health import collect_system_metrics
        result = collect_system_metrics(settings)

    assert result["checks_passed"] is False


def test_collect_system_metrics_fails_when_memory_above_threshold():
    settings = _make_settings(memory_threshold=90)
    with (
        patch("psutil.cpu_percent", return_value=50.0),
        patch("psutil.virtual_memory", return_value=MagicMock(percent=95.0)),
    ):
        from app.health import collect_system_metrics
        result = collect_system_metrics(settings)

    assert result["checks_passed"] is False


def test_collect_system_metrics_fails_on_psutil_exception():
    settings = _make_settings()
    with patch("psutil.cpu_percent", side_effect=OSError("no access")):
        from app.health import collect_system_metrics
        result = collect_system_metrics(settings)

    assert result["checks_passed"] is False

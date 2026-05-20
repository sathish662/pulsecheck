# Design Document: PulseCheck

## Overview

PulseCheck is a lightweight health-monitoring microservice built with [FastAPI](https://fastapi.tiangolo.com/). It exposes a single REST endpoint (`GET /health`) that aggregates system metrics (CPU and memory utilization), optionally checks the reachability of a configured external URL, and returns a structured JSON response indicating overall service health.

The service is designed to be stateless, containerized, and fully configurable through environment variables. It is packaged as a Docker image, orchestrated locally with docker-compose, validated by a pytest test suite, automated through a GitHub Actions CI/CD pipeline, and optionally provisioned with Terraform infrastructure-as-code.

### Key Design Goals

- **Simplicity**: A single endpoint with a well-defined JSON contract.
- **Observability**: Structured log output with per-request correlation IDs.
- **Configurability**: All tuneable parameters driven by environment variables with safe defaults.
- **Portability**: OCI-compliant Docker image that runs identically in development and production.
- **Testability**: Clean separation of concerns enabling unit testing with mocks.

### Technology Choices

| Concern | Choice | Rationale |
|---|---|---|
| Web framework | FastAPI | Async-native, automatic OpenAPI docs, Pydantic validation, high performance |
| System metrics | psutil | Cross-platform, well-maintained, simple API for CPU/memory |
| HTTP client | httpx | Async-native, supports timeouts cleanly, modern replacement for requests |
| Logging | Python `logging` stdlib | No extra dependency; sufficient for structured text output |
| Testing | pytest + pytest-cov | Standard Python testing ecosystem; coverage reporting built-in |
| Containerization | Docker (slim Python base) | Minimal image size, reproducible builds |
| IaC | Terraform (kreuzwerker/docker + hashicorp/aws providers) | Declarative, version-controlled infrastructure |

---

## Architecture

```mermaid
graph TD
    Client["HTTP Client\n(curl / monitoring tool)"]
    FastAPI["FastAPI App\n(main.py)"]
    Router["Health Router\n(health.py)"]
    Config["Config\n(config.py)"]
    SysChecker["System_Checker\n(psutil)"]
    ExtChecker["External_Checker\n(httpx)"]
    Logger["Logger\n(logging stdlib)"]
    EnvVars["Environment Variables"]

    Client -->|"GET /health"| FastAPI
    FastAPI --> Router
    Router --> SysChecker
    Router -->|"if EXTERNAL_CHECK_URL set"| ExtChecker
    Router --> Logger
    Config -->|"reads at startup"| EnvVars
    Config --> Router
    Config --> SysChecker
    Config --> ExtChecker
    Config --> Logger
    FastAPI -->|"JSON response"| Client
```

### Request Flow

1. An HTTP GET request arrives at `/health`.
2. FastAPI routes the request to the health router.
3. The health router invokes the `System_Checker` to collect CPU and memory metrics.
4. If `EXTERNAL_CHECK_URL` is configured, the health router invokes the `External_Checker`.
5. The router aggregates results, determines overall `status` (`"healthy"` or `"degraded"`), and builds the `Health_Response`.
6. The `Logger` middleware emits a structured log entry at INFO level.
7. The JSON response is returned to the caller with HTTP 200.

---

## Components and Interfaces

### `app/config.py` — Config

Reads and validates all environment variables at application startup using Pydantic `BaseSettings`. If any variable is present but invalid, the application raises a `ValueError` with a descriptive message and refuses to start.

```python
class Settings(BaseSettings):
    port: int = 8000                        # PORT, range 1–65535
    cpu_threshold: int = 90                 # CPU_THRESHOLD, range 1–100
    memory_threshold: int = 90             # MEMORY_THRESHOLD, range 1–100
    external_check_timeout: int = 5        # EXTERNAL_CHECK_TIMEOUT, range 1–300
    external_check_url: Optional[str] = None  # EXTERNAL_CHECK_URL
    log_level: str = "INFO"                # LOG_LEVEL: DEBUG|INFO|WARNING|ERROR|CRITICAL
```

Pydantic validators enforce range constraints and the allowed set of log level values. A single `settings` singleton is instantiated at module import time and injected into components via FastAPI's dependency injection.

### `app/health.py` — Health Router, System_Checker, External_Checker

Contains the FastAPI `APIRouter` with the `GET /health` route, plus the two checker functions.

**System_Checker** (`collect_system_metrics`):

```python
def collect_system_metrics(settings: Settings) -> dict:
    """Returns cpu_percent, memory_percent, and per-check pass/fail status."""
```

- Calls `psutil.cpu_percent(interval=None)` and `psutil.virtual_memory().percent`.
- Compares values against `settings.cpu_threshold` and `settings.memory_threshold`.
- On `psutil` exception, marks the affected check as failed.
- Returns a dict with `cpu_percent`, `memory_percent`, and `checks_passed` boolean.

**External_Checker** (`check_external_url`):

```python
async def check_external_url(url: str, timeout: int) -> bool:
    """Returns True if the URL responds with 2xx within timeout, False otherwise."""
```

- Validates the URL scheme is `http` or `https` before making any network call.
- Uses `httpx.AsyncClient` with the configured timeout.
- Returns `False` on timeout, non-2xx response, connection error, or malformed URL.

**Health Router** (`GET /health`):

```python
@router.get("/health")
async def health_check(settings: Settings = Depends(get_settings)) -> HealthResponse:
```

- Calls `collect_system_metrics` and optionally `check_external_url`.
- Determines `status`: `"healthy"` if all checks pass, `"degraded"` otherwise.
- Sets `timestamp` to `datetime.utcnow().isoformat() + "Z"`.
- Returns a `HealthResponse` Pydantic model.
- Wraps execution in a try/except; on unhandled exception returns HTTP 500 with `{"error": "<message>"}`.

### `app/main.py` — Application Entry Point

Creates the FastAPI application instance, registers the health router, configures the logging middleware, and starts Uvicorn when run directly.

```python
app = FastAPI(title="PulseCheck")
app.include_router(health_router)
app.add_middleware(LoggingMiddleware)
```

The `LoggingMiddleware` generates a UUID4 request ID for each incoming request, stores it in a `contextvars.ContextVar`, and emits the structured INFO log entry after the response is sent.

---

## Data Models

### Health Response Schema

```json
{
  "status": "healthy",
  "timestamp": "2024-01-15T12:00:00Z",
  "service": "PulseCheck",
  "checks": {
    "cpu_percent": 42.3,
    "memory_percent": 61.0,
    "external_reachable": true
  }
}
```

`external_reachable` is only present when `EXTERNAL_CHECK_URL` is configured.

When `status` is `"degraded"`:

```json
{
  "status": "degraded",
  "timestamp": "2024-01-15T12:00:01Z",
  "service": "PulseCheck",
  "checks": {
    "cpu_percent": 95.1,
    "memory_percent": 61.0
  }
}
```

### Pydantic Models

```python
class ChecksModel(BaseModel):
    cpu_percent: float          # 0.0–100.0
    memory_percent: float       # 0.0–100.0
    external_reachable: Optional[bool] = None  # omitted when not configured

class HealthResponse(BaseModel):
    status: Literal["healthy", "degraded"]
    timestamp: str              # ISO 8601 UTC
    service: str                # always "PulseCheck"
    checks: ChecksModel

class ErrorResponse(BaseModel):
    error: str                  # non-empty description
```

### Log Entry Format

```
2024-01-15T12:00:00Z INFO  [req_id=abc123] GET /health 200
2024-01-15T12:00:00Z DEBUG [req_id=abc123] external check https://api.example.com -> reachable
2024-01-15T12:00:00Z ERROR [req_id=abc123] Exception: RuntimeError: psutil failed
```

Fields: `UTC_Timestamp`, `level`, `[req_id=<uuid>]`, message.

### Environment Variable Configuration

| Variable | Type | Default | Accepted Values |
|---|---|---|---|
| `PORT` | int | `8000` | 1–65535 |
| `CPU_THRESHOLD` | int | `90` | 1–100 |
| `MEMORY_THRESHOLD` | int | `90` | 1–100 |
| `EXTERNAL_CHECK_TIMEOUT` | int | `5` | 1–300 |
| `EXTERNAL_CHECK_URL` | str | _(absent)_ | Valid http/https URL |
| `LOG_LEVEL` | str | `"INFO"` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` |

### Project Layout

```
pulsecheck/
├── app/
│   ├── main.py          # FastAPI app, middleware, entry point
│   ├── health.py        # Health router, System_Checker, External_Checker
│   └── config.py        # Pydantic Settings, env var validation
├── tests/
│   ├── test_health.py   # Health endpoint tests
│   ├── test_config.py   # Config validation tests
│   └── test_checkers.py # System_Checker and External_Checker unit tests
├── terraform/
│   ├── main.tf
│   ├── provider.tf
│   ├── variables.tf
│   └── outputs.tf
├── .github/
│   └── workflows/
│       └── ci.yml
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── .env.example
└── README.md
```

---

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Timestamp is always a valid ISO 8601 UTC datetime

*For any* GET request to `/health`, the `timestamp` field in the response body must be parseable as a valid ISO 8601 datetime string with UTC offset (`+00:00` or `Z`).

**Validates: Requirements 1.4, 7.5**

---

### Property 2: Status reflects aggregate check results

*For any* combination of CPU utilization, memory utilization, and external reachability values, the `status` field in the Health_Response must be `"healthy"` if and only if all individual checks pass (i.e., CPU ≤ threshold, memory ≤ threshold, and external_reachable is `true` when configured). If any check fails, `status` must be `"degraded"` and the HTTP response code must still be 200.

**Validates: Requirements 1.5, 1.6, 2.3, 2.4, 2.5**

---

### Property 3: Non-GET methods always return 405

*For any* HTTP method other than GET sent to `/health`, the response must have HTTP status 405 (Method Not Allowed).

**Validates: Requirements 1.8**

---

### Property 4: Checks object always contains cpu_percent and memory_percent in valid range

*For any* GET request to `/health`, the `checks` object in the response must contain `cpu_percent` and `memory_percent` as numeric values in the range [0.0, 100.0].

**Validates: Requirements 2.2**

---

### Property 5: External reachability reflects HTTP status code

*For any* configured `EXTERNAL_CHECK_URL`, if the external server responds with an HTTP status code in [200, 299] within the timeout, `external_reachable` must be `true`; for any status code outside [200, 299] or a timeout/connection error, `external_reachable` must be `false` and `status` must be `"degraded"`.

**Validates: Requirements 3.2, 3.3, 3.4**

---

### Property 6: Malformed external URLs never trigger a network call

*For any* string that is not a valid `http://` or `https://` URL (e.g., missing scheme, empty string, non-HTTP scheme), the External_Checker must set `external_reachable` to `false` without making any outbound network connection.

**Validates: Requirements 3.6**

---

### Property 7: Config accepts all in-range values and rejects all out-of-range values

*For any* integer value in the accepted range for a given config variable (`PORT`: 1–65535, `CPU_THRESHOLD`: 1–100, `MEMORY_THRESHOLD`: 1–100, `EXTERNAL_CHECK_TIMEOUT`: 1–300), the Config must accept it without error. *For any* integer value outside the accepted range, the Config must reject it with an error message that names the offending variable and its accepted range.

**Validates: Requirements 4.1, 4.2, 4.3, 4.4, 4.7**

---

### Property 8: Config accepts only valid log level strings

*For any* string in `{DEBUG, INFO, WARNING, ERROR, CRITICAL}`, the Config must accept it as a valid `LOG_LEVEL`. *For any* string not in that set, the Config must reject it with an error message naming `LOG_LEVEL` and the accepted values.

**Validates: Requirements 4.6, 4.7**

---

### Property 9: Every request log entry contains required correlation fields

*For any* GET request to `/health`, the Logger must emit exactly one INFO-level log entry containing the HTTP method, the path `/health`, the response status code, and a non-empty unique request identifier.

**Validates: Requirements 5.1**

---

### Property 10: Log entries always include timestamp, level, and message

*For any* log entry emitted by the Logger (at any level), the entry must contain a valid ISO 8601 UTC timestamp, a log level string, and a non-empty message.

**Validates: Requirements 5.4**

---

### Property 11: Log level filtering is respected

*For any* configured `LOG_LEVEL` value, log entries with a severity strictly below that level must not be emitted by the Logger.

**Validates: Requirements 5.5**

---

## Error Handling

### Startup Errors

- **Invalid environment variable**: `Config` raises `ValueError` at startup with a message identifying the variable name and accepted range/set. The application exits with a non-zero code before accepting any requests.
- **Missing required dependency**: If `psutil` or `httpx` cannot be imported, the application fails at import time with a clear `ImportError`.

### Request-Time Errors

| Scenario | Behavior |
|---|---|
| `psutil` raises exception during metric collection | Affected check marked failed; `status` set to `"degraded"`; exception logged at ERROR level |
| `httpx` timeout during external check | `external_reachable` set to `false`; `status` set to `"degraded"`; logged at DEBUG level as `"unreachable"` |
| `httpx` connection error during external check | Same as timeout |
| Malformed `EXTERNAL_CHECK_URL` | `external_reachable` set to `false` without network call; logged at DEBUG level |
| Unhandled exception in route handler | HTTP 500 returned with `{"error": "<exception message>"}`; exception logged at ERROR level |
| Non-GET method on `/health` | FastAPI returns HTTP 405 automatically via method routing |

### Error Response Schema

```json
{
  "error": "Internal server error: <description>"
}
```

The `error` field is always a non-empty string. No stack traces are exposed in the response body.

---

## Testing Strategy

### Dual Testing Approach

PulseCheck uses both example-based unit tests and property-based tests for comprehensive coverage.

- **Unit tests** verify specific examples, integration points, and edge cases.
- **Property tests** verify universal properties across many generated inputs, catching edge cases that example tests miss.

### Property-Based Testing Library

**Library**: [Hypothesis](https://hypothesis.readthedocs.io/) for Python.

Each property test is configured with `@settings(max_examples=100)` to run a minimum of 100 iterations. Each test is tagged with a comment referencing the design property it validates:

```python
# Feature: pulse-check, Property 2: Status reflects aggregate check results
@given(
    cpu=st.floats(min_value=0.0, max_value=100.0),
    memory=st.floats(min_value=0.0, max_value=100.0),
)
@settings(max_examples=100)
def test_status_reflects_check_results(cpu, memory):
    ...
```

### Unit Test Coverage

The test suite must achieve ≥ 80% line coverage across `app/`. Tests are organized as follows:

**`tests/test_health.py`** — Health endpoint integration tests:
- GET /health returns 200 with all required fields (Req 1.1, 1.2, 1.3)
- GET /health with all checks passing returns `status: "healthy"` (Req 1.5, 7.1, 7.7)
- GET /health with mocked high CPU returns `status: "degraded"` (Req 2.3, 7.3)
- GET /health with mocked high memory returns `status: "degraded"` (Req 2.4)
- GET /health with mocked external connection error returns `external_reachable: false` (Req 3.4, 7.4)
- GET /health with mocked psutil exception returns `status: "degraded"` (Req 2.6, 7.8)
- Non-GET methods return 405 (Req 1.8)
- Unhandled exception returns 500 with error field (Req 1.7)

**`tests/test_config.py`** — Config validation tests:
- Valid values for each variable are accepted
- Out-of-range values are rejected with descriptive error messages
- Missing optional variables use defaults
- Invalid LOG_LEVEL falls back to INFO with a WARNING log

**`tests/test_checkers.py`** — Unit tests for System_Checker and External_Checker:
- `collect_system_metrics` returns values in [0.0, 100.0]
- `check_external_url` returns `True` for 2xx responses
- `check_external_url` returns `False` for non-2xx responses
- `check_external_url` returns `False` on timeout
- `check_external_url` returns `False` for malformed URLs without network call

### Property Test Coverage

Each correctness property maps to one Hypothesis property test:

| Property | Test | Hypothesis Strategy |
|---|---|---|
| P1: Timestamp validity | `test_timestamp_is_valid_iso8601` | `st.none()` (no input variation; call endpoint and parse) |
| P2: Status reflects checks | `test_status_reflects_check_results` | `st.floats(0, 100)` for cpu/memory, `st.booleans()` for external |
| P3: Non-GET → 405 | `test_non_get_methods_return_405` | `st.sampled_from(["POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"])` |
| P4: Checks range | `test_checks_values_in_range` | `st.floats(0, 100)` for mocked psutil values |
| P5: External reachability | `test_external_reachability_by_status_code` | `st.integers(100, 599)` for HTTP status codes |
| P6: Malformed URL → no network | `test_malformed_url_no_network_call` | `st.text()` filtered to exclude valid http/https URLs |
| P7: Config range validation | `test_config_range_validation` | `st.integers()` for each config variable |
| P8: Config log level validation | `test_config_log_level_validation` | `st.text()` for log level strings |
| P9: Request log fields | `test_request_log_contains_required_fields` | `st.none()` (call endpoint, capture log output) |
| P10: Log entry format | `test_log_entry_format` | `st.text()` for log messages at various levels |
| P11: Log level filtering | `test_log_level_filtering` | `st.sampled_from(["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"])` |

### Infrastructure and IaC Testing

The following are **not** suitable for property-based testing and use alternative strategies:

- **Dockerfile**: Verified by `docker build` in CI; image scanning for non-root user and absent build tools.
- **docker-compose.yml**: Verified by `docker-compose config` (syntax check) and `docker-compose up` smoke test in CI.
- **Terraform**: Verified by `terraform validate` and `terraform plan` in CI; snapshot tests on plan output to detect unintended changes.
- **GitHub Actions workflow**: Verified by running the pipeline on every push/PR.

### CI Test Execution

```bash
# Install dependencies
pip install -r requirements.txt

# Lint
flake8 app/ tests/

# Run tests with coverage
pytest tests/ --cov=app --cov-report=term-missing --cov-fail-under=80

# Docker build
docker build -t pulsecheck:ci .
```

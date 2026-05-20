# Implementation Plan: PulseCheck

## Overview

Implement PulseCheck as a FastAPI microservice with structured logging, environment-variable-driven configuration, Docker containerization, a pytest + Hypothesis test suite, a GitHub Actions CI/CD pipeline, and optional Terraform infrastructure-as-code. Tasks are ordered so each step builds on the previous, ending with full integration.

## Tasks

- [x] 1. Set up project structure and dependencies
  - Create the directory layout: `app/`, `tests/`, `terraform/`, `.github/workflows/`
  - Create `requirements.txt` with pinned versions for `fastapi`, `uvicorn`, `psutil`, `httpx`, `pydantic-settings`, `pytest`, `pytest-cov`, `hypothesis`, `flake8`
  - Create `.env.example` documenting all six environment variables with placeholder values
  - _Requirements: 6.1, 6.2, 6.3, 6.4_

- [x] 2. Implement configuration module
  - [x] 2.1 Create `app/config.py` with Pydantic `BaseSettings` class
    - Define `Settings` with fields: `port` (1–65535, default 8000), `cpu_threshold` (1–100, default 90), `memory_threshold` (1–100, default 90), `external_check_timeout` (1–300, default 5), `external_check_url` (Optional[str], default None), `log_level` (default "INFO")
    - Add Pydantic validators enforcing range constraints and the allowed log-level set
    - Raise `ValueError` with variable name and accepted range/set on invalid input
    - Expose a `get_settings` dependency function returning a cached `Settings` singleton
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7_

  - [ ]* 2.2 Write property test for config range validation
    - **Property 7: Config accepts all in-range values and rejects all out-of-range values**
    - **Validates: Requirements 4.1, 4.2, 4.3, 4.4, 4.7**

  - [ ]* 2.3 Write property test for config log level validation
    - **Property 8: Config accepts only valid log level strings**
    - **Validates: Requirements 4.6, 4.7**

  - [ ]* 2.4 Write unit tests for `app/config.py` in `tests/test_config.py`
    - Test valid values for each variable are accepted
    - Test out-of-range values are rejected with descriptive error messages
    - Test missing optional variables use defaults
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7_

- [x] 3. Implement system and external checkers
  - [x] 3.1 Implement `collect_system_metrics` in `app/health.py`
    - Call `psutil.cpu_percent(interval=None)` and `psutil.virtual_memory().percent`
    - Compare values against `settings.cpu_threshold` and `settings.memory_threshold`
    - On `psutil` exception, mark the affected check as failed and set `checks_passed` to False
    - Return a dict with `cpu_percent`, `memory_percent`, and `checks_passed`
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.6_

  - [ ]* 3.2 Write property test for checks value range
    - **Property 4: Checks object always contains cpu_percent and memory_percent in valid range**
    - **Validates: Requirements 2.2**

  - [x] 3.3 Implement `check_external_url` in `app/health.py`
    - Validate URL scheme is `http` or `https`; return `False` immediately for malformed URLs without making a network call
    - Use `httpx.AsyncClient` with `settings.external_check_timeout`
    - Return `True` for HTTP 2xx responses; return `False` for non-2xx, timeout, or connection error
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.6_

  - [ ]* 3.4 Write property test for external reachability by status code
    - **Property 5: External reachability reflects HTTP status code**
    - **Validates: Requirements 3.2, 3.3, 3.4**

  - [ ]* 3.5 Write property test for malformed URL handling
    - **Property 6: Malformed external URLs never trigger a network call**
    - **Validates: Requirements 3.6**

  - [ ]* 3.6 Write unit tests for checkers in `tests/test_checkers.py`
    - Test `collect_system_metrics` returns values in [0.0, 100.0]
    - Test `check_external_url` returns `True` for 2xx, `False` for non-2xx, `False` on timeout, `False` for malformed URLs
    - _Requirements: 2.1, 2.2, 3.2, 3.3, 3.4, 3.6_

- [x] 4. Implement the health router and response models
  - [x] 4.1 Define Pydantic models in `app/health.py`
    - Implement `ChecksModel` with `cpu_percent: float`, `memory_percent: float`, `external_reachable: Optional[bool] = None`
    - Implement `HealthResponse` with `status: Literal["healthy", "degraded"]`, `timestamp: str`, `service: str`, `checks: ChecksModel`
    - Implement `ErrorResponse` with `error: str`
    - _Requirements: 1.2, 1.3, 1.4, 2.2, 3.2_

  - [x] 4.2 Implement `GET /health` route in `app/health.py`
    - Call `collect_system_metrics`; if `EXTERNAL_CHECK_URL` is set, call `check_external_url`
    - Determine `status`: `"healthy"` if all checks pass, `"degraded"` otherwise
    - Set `timestamp` to `datetime.utcnow().isoformat() + "Z"`
    - Set `service` to `"PulseCheck"`
    - Wrap in try/except; on unhandled exception return HTTP 500 with `ErrorResponse`
    - Omit `external_reachable` from `checks` when `EXTERNAL_CHECK_URL` is not configured
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 2.5, 3.2, 3.5_

  - [ ]* 4.3 Write property test for timestamp validity
    - **Property 1: Timestamp is always a valid ISO 8601 UTC datetime**
    - **Validates: Requirements 1.4, 7.5**

  - [ ]* 4.4 Write property test for status reflecting aggregate check results
    - **Property 2: Status reflects aggregate check results**
    - **Validates: Requirements 1.5, 1.6, 2.3, 2.4, 2.5**

  - [ ]* 4.5 Write property test for non-GET methods returning 405
    - **Property 3: Non-GET methods always return 405**
    - **Validates: Requirements 1.8**

- [x] 5. Checkpoint — Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 6. Implement logging middleware and wire the application
  - [x] 6.1 Implement `LoggingMiddleware` in `app/main.py`
    - Generate a UUID4 request ID per request using `contextvars.ContextVar`
    - Emit one INFO-level structured log entry after the response is sent, including HTTP method, path, response status code, and request ID
    - Format all log entries as: `UTC_Timestamp LEVEL [req_id=<uuid>] message`
    - Configure the Python `logging` stdlib handler to respect `settings.log_level`
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6_

  - [x] 6.2 Create `app/main.py` application entry point
    - Instantiate `FastAPI(title="PulseCheck")`
    - Register the health router via `app.include_router`
    - Add `LoggingMiddleware`
    - Start Uvicorn on `settings.port` when run directly
    - _Requirements: 1.1, 5.1, 5.4_

  - [ ]* 6.3 Write property test for request log fields
    - **Property 9: Every request log entry contains required correlation fields**
    - **Validates: Requirements 5.1**

  - [ ]* 6.4 Write property test for log entry format
    - **Property 10: Log entries always include timestamp, level, and message**
    - **Validates: Requirements 5.4**

  - [ ]* 6.5 Write property test for log level filtering
    - **Property 11: Log level filtering is respected**
    - **Validates: Requirements 5.5**

  - [ ]* 6.6 Write integration tests for the health endpoint in `tests/test_health.py`
    - Test GET /health returns 200 with all required fields (Req 1.1, 1.2, 1.3)
    - Test all checks passing returns `status: "healthy"` (Req 1.5, 7.1, 7.7)
    - Test mocked high CPU returns `status: "degraded"` (Req 2.3, 7.3)
    - Test mocked high memory returns `status: "degraded"` (Req 2.4)
    - Test mocked external connection error returns `external_reachable: false` (Req 3.4, 7.4)
    - Test mocked psutil exception returns `status: "degraded"` (Req 2.6, 7.8)
    - Test non-GET methods return 405 (Req 1.8)
    - Test unhandled exception returns 500 with `error` field (Req 1.7)
    - Test `timestamp` parses as valid ISO 8601 UTC datetime (Req 7.5)
    - _Requirements: 1.1–1.8, 2.3, 2.4, 2.6, 3.4, 7.1–7.8_

- [x] 7. Checkpoint — Ensure all tests pass with ≥ 80% coverage
  - Run `pytest tests/ --cov=app --cov-report=term-missing --cov-fail-under=80`
  - Ensure all tests pass, ask the user if questions arise.

- [x] 8. Containerize the application
  - [x] 8.1 Write `Dockerfile`
    - Use a slim official Python base image
    - Create a named non-root user (`appuser`) and switch to it
    - Copy `requirements.txt` and install only runtime dependencies
    - Copy `app/` source
    - Expose `PORT` (default 8000)
    - Add `HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3` calling `/health`
    - Ensure build-time tools are absent from the final image layer
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5, 8.6_

  - [x] 8.2 Write `docker-compose.yml`
    - Define a `pulsecheck` service that builds from the local Dockerfile
    - Map container port to host port from `.env` or default 8000
    - Pass all six runtime config variables via `env_file` or `environment` block
    - Define a named volume or bind mount for log files if file-based logging is enabled
    - _Requirements: 9.1, 9.2, 9.3, 9.4_

- [x] 9. Set up GitHub Actions CI/CD pipeline
  - [x] 9.1 Create `.github/workflows/ci.yml`
    - Trigger on push to any branch and on pull requests targeting `main`
    - Stages in order: checkout → Python 3.11 setup → dependency install (with `requirements.txt` hash cache) → flake8 lint on `app/` and `tests/` → pytest with coverage → Docker image build → deployment simulation (echo success)
    - Fail and skip subsequent stages on lint or test failure
    - _Requirements: 10.1, 10.2, 10.3, 10.4, 10.5, 10.6_

- [x] 10. Write Terraform infrastructure-as-code
  - [x] 10.1 Create `terraform/provider.tf`
    - Declare required providers (kreuzwerker/docker and hashicorp/aws) with explicit version constraints using `~>` or `>=`
    - _Requirements: 11.1_

  - [x] 10.2 Create `terraform/variables.tf`
    - Declare `image_name`, `container_name`, `host_port`, and `deployment_target` (valid values: `"docker"` or `"aws"`) with `description` and `default` attributes
    - _Requirements: 11.2_

  - [x] 10.3 Create `terraform/outputs.tf`
    - Declare output values for service URL and container/instance identifier
    - _Requirements: 11.3_

  - [x] 10.4 Create `terraform/main.tf`
    - Use `deployment_target` variable to conditionally provision either a local Docker container or an AWS EC2 instance
    - Reference Docker image by `image_name` variable
    - Ensure switching targets requires only changing `deployment_target`, with no edits to other `.tf` files
    - _Requirements: 11.4, 11.5, 11.6_

- [x] 11. Write README documentation
  - [x] 11.1 Create `README.md` at the project root
    - Include project overview, ASCII architecture diagram, setup instructions, Docker commands, CI/CD explanation, Terraform usage, and API endpoint examples
    - Include a `curl` example for GET /health with expected JSON response
    - Include a "Design Decisions & Scalability" section covering FastAPI rationale, Docker rationale, CI/CD reliability, and Terraform consistency
    - Include an environment variable table with columns: name, description, default, accepted values/range
    - _Requirements: 12.1, 12.2, 12.3, 12.4_

- [x] 12. Final checkpoint — Ensure all tests pass
  - Run `pytest tests/ --cov=app --cov-report=term-missing --cov-fail-under=80` and `docker build -t pulsecheck:ci .`
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation at logical milestones
- Property tests use [Hypothesis](https://hypothesis.readthedocs.io/) with `@settings(max_examples=100)`
- Unit tests and property tests are complementary — both are needed for full coverage
- The design document's Correctness Properties section maps 1-to-1 to property test sub-tasks

## Task Dependency Graph

```json
{
  "waves": [
    {
      "id": 0,
      "tasks": ["1"]
    },
    {
      "id": 1,
      "tasks": ["2.1", "10.1"]
    },
    {
      "id": 2,
      "tasks": ["2.2", "2.3", "2.4", "3.1", "3.3", "10.2", "10.3"]
    },
    {
      "id": 3,
      "tasks": ["3.2", "3.4", "3.5", "3.6", "4.1", "10.4"]
    },
    {
      "id": 4,
      "tasks": ["4.2"]
    },
    {
      "id": 5,
      "tasks": ["4.3", "4.4", "4.5", "5", "6.1"]
    },
    {
      "id": 6,
      "tasks": ["6.2"]
    },
    {
      "id": 7,
      "tasks": ["6.3", "6.4", "6.5", "6.6", "7", "8.1", "11.1"]
    },
    {
      "id": 8,
      "tasks": ["8.2", "9.1"]
    },
    {
      "id": 9,
      "tasks": ["12"]
    }
  ]
}
```

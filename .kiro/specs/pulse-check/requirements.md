# Requirements Document

## Introduction

PulseCheck is a lightweight health-monitoring microservice built with FastAPI. It exposes a REST `/health` endpoint that reports system status, CPU and memory usage, and optionally checks the reachability of an external API. The service is containerized with Docker, tested with pytest, deployed via docker-compose, automated through a GitHub Actions CI/CD pipeline, and optionally provisioned with Terraform infrastructure-as-code.

## Glossary

- **PulseCheck**: The health-monitoring microservice being built.
- **Health_Endpoint**: The `/health` REST endpoint exposed by PulseCheck.
- **Health_Response**: The JSON payload returned by the Health_Endpoint.
- **System_Checker**: The internal component that collects CPU and memory metrics.
- **External_Checker**: The optional component that tests reachability of a configured external URL.
- **Logger**: The structured logging component used throughout PulseCheck.
- **Config**: The environment-variable-driven configuration component.
- **Docker_Image**: The OCI-compliant container image built from the Dockerfile.
- **Compose_Stack**: The local deployment stack defined in docker-compose.yml.
- **CI_Pipeline**: The GitHub Actions workflow that automates build, test, lint, and deployment steps.
- **Terraform_Module**: The Terraform configuration files that provision deployment infrastructure.
- **UTC_Timestamp**: An ISO 8601 timestamp in UTC (e.g., `2024-01-15T12:00:00Z`).

---

## Requirements

### Requirement 1: Health Endpoint

**User Story:** As an operator, I want to query a `/health` endpoint, so that I can determine whether the PulseCheck service is running and healthy.

#### Acceptance Criteria

1. THE Health_Endpoint SHALL accept HTTP GET requests at the path `/health`.
2. WHEN a GET request is received at `/health`, THE Health_Endpoint SHALL respond with HTTP status 200 and a JSON body containing the fields `status`, `timestamp`, and `service`.
3. WHEN a GET request is received at `/health`, THE Health_Endpoint SHALL set `service` to the string `"PulseCheck"` in the Health_Response.
4. WHEN a GET request is received at `/health`, THE Health_Endpoint SHALL set `timestamp` to the current UTC_Timestamp formatted as ISO 8601 (e.g., `2024-01-15T12:00:00Z`) in the Health_Response.
5. WHEN all system checks pass, THE Health_Endpoint SHALL set `status` to `"healthy"` in the Health_Response.
6. WHEN any system check fails, THE Health_Endpoint SHALL set `status` to `"degraded"` in the Health_Response and respond with HTTP status 200.
7. IF an unhandled exception occurs during request processing, THEN THE Health_Endpoint SHALL respond with HTTP status 500 and a JSON body containing an `error` field whose value is a non-empty string describing the failure.
8. WHEN a request is received at `/health` using any HTTP method other than GET, THE Health_Endpoint SHALL respond with HTTP status 405 (Method Not Allowed).

---

### Requirement 2: System Health Checks

**User Story:** As an operator, I want the health endpoint to report CPU and memory usage, so that I can detect resource exhaustion before it causes failures.

#### Acceptance Criteria

1. WHEN a GET request is received at `/health`, THE System_Checker SHALL collect the current CPU utilization percentage and current memory utilization percentage.
2. WHEN a GET request is received at `/health`, THE Health_Endpoint SHALL include a `checks` object in the Health_Response containing `cpu_percent` and `memory_percent` as numeric fields with values in the range 0.0 to 100.0.
3. IF CPU utilization exceeds the threshold defined in Config, THEN THE System_Checker SHALL report the CPU check as failed.
4. IF memory utilization exceeds the threshold defined in Config, THEN THE System_Checker SHALL report the memory check as failed.
5. WHEN any individual check within `checks` is failed, THE Health_Endpoint SHALL set `status` to `"degraded"` in the Health_Response; WHEN all checks pass, THE Health_Endpoint SHALL set `status` to `"healthy"`.
6. IF the System_Checker fails to collect CPU or memory metrics due to an exception, THEN THE Health_Endpoint SHALL mark the affected check as failed and set `status` to `"degraded"` in the Health_Response.

---

### Requirement 3: Optional External API Reachability Check

**User Story:** As an operator, I want the service to optionally verify that an external API is reachable, so that I can detect upstream dependency failures.

#### Acceptance Criteria

1. WHERE the `EXTERNAL_CHECK_URL` environment variable is set, THE External_Checker SHALL send an HTTP GET request to the configured URL during each health check.
2. WHERE the `EXTERNAL_CHECK_URL` environment variable is set, THE Health_Endpoint SHALL include an `external_reachable` boolean field in the `checks` object of the Health_Response.
3. WHEN the external URL responds with HTTP status 200–299 within 10 seconds, THE External_Checker SHALL set `external_reachable` to `true`.
4. IF the external URL does not respond within the timeout defined in Config or returns a non-2xx status, THEN THE External_Checker SHALL set `external_reachable` to `false`, report the check as failed, and THE Health_Endpoint SHALL set `status` to `"degraded"` in the Health_Response.
5. WHERE the `EXTERNAL_CHECK_URL` environment variable is not set, THE Health_Endpoint SHALL omit the `external_reachable` field from the Health_Response.
6. IF the `EXTERNAL_CHECK_URL` environment variable is set to a malformed URL that cannot be parsed as a valid HTTP or HTTPS URL, THEN THE External_Checker SHALL set `external_reachable` to `false` and report the check as failed without attempting a network connection.

---

### Requirement 4: Configuration via Environment Variables

**User Story:** As a DevOps engineer, I want all tuneable parameters to be driven by environment variables, so that I can configure the service without rebuilding the image.

#### Acceptance Criteria

1. THE Config SHALL read the service port from the `PORT` environment variable, defaulting to `8000` when the variable is absent, and SHALL accept integer values in the range 1 to 65535.
2. THE Config SHALL read the CPU alert threshold (percentage) from the `CPU_THRESHOLD` environment variable, defaulting to `90` when the variable is absent, and SHALL accept integer values in the range 1 to 100.
3. THE Config SHALL read the memory alert threshold (percentage) from the `MEMORY_THRESHOLD` environment variable, defaulting to `90` when the variable is absent, and SHALL accept integer values in the range 1 to 100.
4. THE Config SHALL read the external check timeout (seconds) from the `EXTERNAL_CHECK_TIMEOUT` environment variable, defaulting to `5` when the variable is absent, and SHALL accept integer values in the range 1 to 300.
5. THE Config SHALL read the optional external check URL from the `EXTERNAL_CHECK_URL` environment variable, treating an absent variable as disabled.
6. THE Config SHALL read the log level from the `LOG_LEVEL` environment variable, defaulting to `"INFO"` when the variable is absent, and SHALL accept only the values `DEBUG`, `INFO`, `WARNING`, `ERROR`, and `CRITICAL`.
7. IF any environment variable is present but holds a value outside its accepted range or not in its accepted set, THEN THE Config SHALL refuse to start and SHALL emit an error message indicating which variable is invalid and what the accepted range or set of values is.

---

### Requirement 5: Logging

**User Story:** As a developer, I want structured log output for every request and error, so that I can diagnose issues in production.

#### Acceptance Criteria

1. WHEN a GET request is received at `/health` and a response is sent, THE Logger SHALL emit a log entry at INFO level including the HTTP method, path, response status code, and a unique request identifier for correlation.
2. WHEN an exception is caught during request processing, THE Logger SHALL emit a log entry at ERROR level including the exception type and message.
3. WHEN the External_Checker performs a reachability check, THE Logger SHALL emit a log entry at DEBUG level including the target URL and the outcome as either `"reachable"` or `"unreachable"`.
4. THE Logger SHALL format all log entries as structured text including a UTC_Timestamp in ISO 8601 format, log level, and message.
5. THE Config SHALL control the minimum log level emitted by the Logger; valid levels are `DEBUG`, `INFO`, `WARNING`, `ERROR`, and `CRITICAL`.
6. IF the `LOG_LEVEL` environment variable is absent or set to an unrecognised value, THEN THE Logger SHALL default to `INFO` level and emit a WARNING log entry indicating the fallback.

---

### Requirement 6: Project Structure and Dependencies

**User Story:** As a developer, I want a clean project layout with explicit dependencies, so that I can onboard quickly and reproduce the environment reliably.

#### Acceptance Criteria

1. THE PulseCheck SHALL include a `requirements.txt` file listing all runtime Python dependencies with pinned version specifiers using the `==` operator (e.g., `fastapi==0.110.0`) to ensure reproducible installs.
2. THE PulseCheck SHALL organise source code under an `app/` directory containing at minimum `main.py`, `health.py`, and `config.py`.
3. THE PulseCheck SHALL include a `tests/` directory containing pytest test modules named following the `test_*.py` convention so that pytest discovers them automatically.
4. THE PulseCheck SHALL include a `.env.example` file documenting all supported environment variables with non-empty placeholder values (e.g., `CPU_THRESHOLD=90`) so that a developer can copy the file to `.env` and run the service immediately.

---

### Requirement 7: Unit Tests

**User Story:** As a developer, I want a pytest test suite covering the health endpoint and system checks, so that regressions are caught automatically.

#### Acceptance Criteria

1. THE PulseCheck test suite SHALL include a test that sends a GET request to `/health` with all system check values within their configured thresholds and verifies the response has HTTP status 200 and `status` equal to `"healthy"`.
2. THE PulseCheck test suite SHALL include tests that verify the Health_Response body contains `status`, `timestamp`, `service`, and `checks` fields.
3. THE PulseCheck test suite SHALL include a test that mocks the System_Checker to return a CPU or memory value exceeding its configured threshold and verifies that `status` is `"degraded"` in the Health_Response.
4. THE PulseCheck test suite SHALL include a test that mocks the External_Checker's HTTP call to raise a connection error and verifies that `external_reachable` is `false` in the Health_Response.
5. THE PulseCheck test suite SHALL include a test that parses the `timestamp` field from a Health_Response as an ISO 8601 datetime with UTC offset `+00:00` and verifies the result is a valid datetime object.
6. THE PulseCheck test suite SHALL achieve a minimum of 80% line coverage across the `app/` directory on a single full test run.
7. THE PulseCheck test suite SHALL include a test that mocks all system checks to return values within their thresholds and verifies that `status` is `"healthy"` in the Health_Response.
8. THE PulseCheck test suite SHALL include a test that mocks a system check to raise an exception and verifies that `status` is `"degraded"` and the affected check is reflected as failed in the `checks` field of the Health_Response.

---

### Requirement 8: Containerization

**User Story:** As a DevOps engineer, I want the service packaged as a Docker image, so that it runs consistently across environments.

#### Acceptance Criteria

1. THE Docker_Image SHALL be built from a lightweight official Python base image (slim or alpine variant).
2. THE Docker_Image SHALL expose the port defined by the `PORT` environment variable, defaulting to `8000`.
3. THE Docker_Image SHALL include a `HEALTHCHECK` instruction configured with `--interval=30s`, `--timeout=5s`, `--start-period=10s`, and `--retries=3` that calls the `/health` endpoint.
4. WHEN the Docker_Image is built, THE Docker_Image SHALL install only the packages listed in `requirements.txt` and exclude development tooling.
5. THE Docker_Image SHALL run the application as a named non-root user (e.g., `appuser`) created within the Dockerfile.
6. THE Dockerfile SHALL ensure that build-time dependencies (e.g., compilers, build tools) are absent from the final image layers, verified by the absence of such packages in the final stage.

---

### Requirement 9: Docker Compose Local Deployment

**User Story:** As a developer, I want to start the full stack with a single command, so that I can run and test the service locally without manual setup.

#### Acceptance Criteria

1. THE Compose_Stack SHALL define a service named `pulsecheck` that builds from the local Dockerfile.
2. WHEN `docker-compose up --build` is executed, THE Compose_Stack SHALL start the `pulsecheck` service and map the container port to the host port defined in the `.env` file or default `8000`, such that the service accepts HTTP requests on the mapped host port.
3. THE Compose_Stack SHALL pass the application's required runtime configuration variables (`PORT`, `CPU_THRESHOLD`, `MEMORY_THRESHOLD`, `EXTERNAL_CHECK_TIMEOUT`, `EXTERNAL_CHECK_URL`, `LOG_LEVEL`) to the `pulsecheck` container via an `env_file` or `environment` block.
4. IF file-based logging is enabled, THEN THE Compose_Stack SHALL define a named volume or bind mount that maps the host log directory to the container path where the application writes log files.

---

### Requirement 10: CI/CD Pipeline

**User Story:** As a DevOps engineer, I want an automated pipeline that lints, tests, builds, and simulates deployment on every push and pull request, so that broken changes are caught before merging.

#### Acceptance Criteria

1. THE CI_Pipeline SHALL trigger on every push to any branch and on every pull request targeting the `main` branch.
2. THE CI_Pipeline SHALL execute the following ordered stages: checkout, Python 3.11 setup, dependency installation, linting with flake8 scoped to the project source directory, pytest execution, Docker image build, and deployment simulation.
3. WHEN the flake8 linting stage detects style violations, THE CI_Pipeline SHALL fail the pipeline, report the violations, and skip all subsequent stages.
4. WHEN any pytest test fails, THE CI_Pipeline SHALL fail the pipeline and report the failing tests.
5. WHEN all prior stages pass, THE CI_Pipeline SHALL build the Docker image and emit a deployment success message to stdout.
6. THE CI_Pipeline SHALL cache Python dependencies between runs using a cache key derived from the hash of `requirements.txt` to reduce pipeline execution time.

---

### Requirement 11: Terraform Infrastructure as Code

**User Story:** As a DevOps engineer, I want Terraform configuration files that provision the deployment infrastructure, so that environments can be created and destroyed reproducibly.

#### Acceptance Criteria

1. THE Terraform_Module SHALL include a `provider.tf` file declaring the required provider with an explicit version constraint using the `~>` or `>=` operator (e.g., `~> 3.0`).
2. THE Terraform_Module SHALL include a `variables.tf` file declaring all input variables with `description` and `default` attributes, including at minimum: `image_name`, `container_name`, `host_port`, and `deployment_target` (valid values: `"docker"` or `"aws"`).
3. THE Terraform_Module SHALL include an `outputs.tf` file declaring output values for the service URL and container or instance identifier.
4. THE Terraform_Module SHALL include a `main.tf` file that uses the `deployment_target` variable to conditionally provision either a local Docker container resource or an AWS EC2 instance resource for running PulseCheck.
5. WHERE the Docker provider is used, THE Terraform_Module SHALL reference the Docker_Image by the `image_name` variable pointing to the image built from the local Dockerfile.
6. THE Terraform_Module SHALL be structured so that switching between Docker and AWS deployment is achieved solely by changing the `deployment_target` variable value, with no modifications required to `main.tf`, `provider.tf`, `variables.tf`, or `outputs.tf`.

---

### Requirement 12: Documentation

**User Story:** As a developer or operator, I want a professional README that explains the project end-to-end, so that I can set up, run, and extend PulseCheck without prior knowledge.

#### Acceptance Criteria

1. THE PulseCheck SHALL include a `README.md` at the project root containing: a project overview, an ASCII architecture diagram depicting the major components (client, FastAPI app, System_Checker, External_Checker) and their interactions, setup instructions, Docker commands, CI/CD explanation, Terraform usage instructions, and API endpoint examples for all documented endpoints.
2. THE README.md SHALL include a `curl` example demonstrating a successful GET request to `/health` and the expected JSON response containing `status`, `timestamp`, `service`, and `checks` fields.
3. THE README.md SHALL include a "Design Decisions & Scalability" section containing at minimum: the rationale for choosing FastAPI, the rationale for Docker containerization, how the CI/CD pipeline improves reliability, and how Terraform enables infrastructure consistency.
4. THE README.md SHALL include a table documenting all supported environment variables with columns for variable name, description, default value, and accepted values or range.

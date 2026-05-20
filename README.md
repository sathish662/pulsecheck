# PulseCheck

A lightweight health-monitoring microservice built with FastAPI. PulseCheck exposes a single `GET /health` endpoint that reports system status, CPU and memory utilization, and optionally checks the reachability of an external API. It is containerized with Docker, tested with pytest and Hypothesis, automated through a GitHub Actions CI/CD pipeline, and optionally provisioned with Terraform.

---

## Architecture

```
                        ┌─────────────────────────────────────────────────┐
                        │                  PulseCheck                     │
                        │                                                 │
  ┌──────────────┐      │  ┌─────────────────────────────────────────┐   │
  │  HTTP Client │      │  │           FastAPI App (main.py)         │   │
  │  (curl /     │─────▶│  │  ┌──────────────────────────────────┐  │   │
  │  monitoring) │      │  │  │   Health Router (health.py)      │  │   │
  └──────────────┘      │  │  │                                  │  │   │
         ▲              │  │  │  ┌─────────────────────────┐    │  │   │
         │              │  │  │  │   System_Checker        │    │  │   │
         │ JSON         │  │  │  │   (psutil)              │    │  │   │
         │ response     │  │  │  │   cpu_percent           │    │  │   │
         │              │  │  │  │   memory_percent        │    │  │   │
         │              │  │  │  └─────────────────────────┘    │  │   │
         │              │  │  │                                  │  │   │
         │              │  │  │  ┌─────────────────────────┐    │  │   │
         │              │  │  │  │   External_Checker      │    │  │   │
         │              │  │  │  │   (httpx)               │    │  │   │
         │              │  │  │  │   [if EXTERNAL_CHECK_   │    │  │   │
         │              │  │  │  │    URL is set]          │    │  │   │
         │              │  │  │  └─────────────────────────┘    │  │   │
         │              │  │  │                                  │  │   │
         │              │  │  │  ┌─────────────────────────┐    │  │   │
         │              │  │  │  │   Logger                │    │  │   │
         │              │  │  │  │   (logging stdlib)      │    │  │   │
         │              │  │  │  └─────────────────────────┘    │  │   │
         │              │  │  └──────────────────────────────────┘  │   │
         │              │  └─────────────────────────────────────────┘   │
         │              │                    │                            │
         │              │  ┌─────────────────▼──────────────────────┐   │
         └──────────────│──│   Config (config.py)                   │   │
                        │  │   Reads environment variables at       │   │
                        │  │   startup via Pydantic BaseSettings    │   │
                        │  └────────────────────────────────────────┘   │
                        │                    │                            │
                        └────────────────────│────────────────────────────┘
                                             │
                              ┌──────────────▼──────────────┐
                              │     Environment Variables    │
                              │  PORT, CPU_THRESHOLD,        │
                              │  MEMORY_THRESHOLD,           │
                              │  EXTERNAL_CHECK_TIMEOUT,     │
                              │  EXTERNAL_CHECK_URL,         │
                              │  LOG_LEVEL                   │
                              └─────────────────────────────┘
```

**Request flow:**

1. An HTTP GET request arrives at `/health`.
2. FastAPI routes it through `LoggingMiddleware` (assigns a UUID4 correlation ID) to the health router.
3. The health router calls `System_Checker` to collect CPU and memory metrics via psutil.
4. If `EXTERNAL_CHECK_URL` is configured, the health router calls `External_Checker` to probe the URL via httpx.
5. The router aggregates results, sets `status` to `"healthy"` or `"degraded"`, and returns a JSON response.
6. `LoggingMiddleware` emits a structured INFO log entry with the method, path, status code, and request ID.

---

## Project Structure

```
pulsecheck/
├── app/
│   ├── main.py          # FastAPI app, LoggingMiddleware, entry point
│   ├── health.py        # Health router, System_Checker, External_Checker, Pydantic models
│   └── config.py        # Pydantic Settings, environment variable validation
├── tests/
│   ├── test_health.py   # Health endpoint integration tests
│   ├── test_config.py   # Config validation tests
│   └── test_checkers.py # System_Checker and External_Checker unit tests
├── terraform/
│   ├── main.tf          # Conditional Docker / AWS provisioning
│   ├── provider.tf      # Provider declarations with version constraints
│   ├── variables.tf     # Input variables with descriptions and defaults
│   └── outputs.tf       # Service URL and identifier outputs
├── .github/
│   └── workflows/
│       └── ci.yml       # GitHub Actions CI/CD pipeline
├── Dockerfile           # Multi-stage image with non-root user
├── docker-compose.yml   # Local development stack
├── requirements.txt     # Pinned Python dependencies
├── .env.example         # Environment variable template
└── README.md
```

---

## Setup Instructions

### Prerequisites

- Python 3.11+
- Docker and Docker Compose
- (Optional) Terraform >= 1.3.0

### Local Development (without Docker)

```bash
# 1. Clone the repository
git clone <repository-url>
cd pulsecheck

# 2. Create a virtual environment and activate it
python -m venv .venv
source .venv/bin/activate        # Linux / macOS
.venv\Scripts\activate           # Windows

# 3. Install dependencies
pip install -r requirements.txt

# 4. Copy the environment template and adjust values
cp .env.example .env

# 5. Start the service
python -m app.main
```

The service will be available at `http://localhost:8000`.

### Running Tests

```bash
# Run the full test suite with coverage
pytest tests/ --cov=app --cov-report=term-missing --cov-fail-under=80

# Run linting
flake8 app/ tests/
```

---

## Docker Commands

### Build the image

```bash
docker build -t pulsecheck:latest .
```

### Run a container directly

```bash
docker run --rm -p 8000:8000 \
  -e PORT=8000 \
  -e CPU_THRESHOLD=90 \
  -e MEMORY_THRESHOLD=90 \
  -e LOG_LEVEL=INFO \
  pulsecheck:latest
```

### Start the full stack with Docker Compose

```bash
# Start (builds the image if not already built)
docker-compose up --build

# Start in detached mode
docker-compose up --build -d

# Stop and remove containers
docker-compose down

# View logs
docker-compose logs -f pulsecheck
```

The service maps to the host port defined in your `.env` file (default `8000`).

---

## API Endpoint Examples

### GET /health

Returns the current health status of the service.

**Request:**

```bash
curl -s http://localhost:8000/health
```

**Expected response (all checks passing):**

```json
{
  "status": "healthy",
  "timestamp": "2024-01-15T12:00:00Z",
  "service": "PulseCheck",
  "checks": {
    "cpu_percent": 12.5,
    "memory_percent": 43.2
  }
}
```

**Expected response (with external check configured):**

```bash
curl -s http://localhost:8000/health
```

```json
{
  "status": "healthy",
  "timestamp": "2024-01-15T12:00:00Z",
  "service": "PulseCheck",
  "checks": {
    "cpu_percent": 12.5,
    "memory_percent": 43.2,
    "external_reachable": true
  }
}
```

**Expected response (degraded — CPU threshold exceeded):**

```json
{
  "status": "degraded",
  "timestamp": "2024-01-15T12:00:01Z",
  "service": "PulseCheck",
  "checks": {
    "cpu_percent": 95.1,
    "memory_percent": 43.2
  }
}
```

**Response fields:**

| Field | Type | Description |
|---|---|---|
| `status` | string | `"healthy"` if all checks pass; `"degraded"` if any check fails |
| `timestamp` | string | ISO 8601 UTC timestamp of the response |
| `service` | string | Always `"PulseCheck"` |
| `checks.cpu_percent` | float | Current CPU utilization (0.0–100.0) |
| `checks.memory_percent` | float | Current memory utilization (0.0–100.0) |
| `checks.external_reachable` | boolean | Present only when `EXTERNAL_CHECK_URL` is configured |

**Error response (HTTP 500):**

```json
{
  "error": "Internal server error: <description>"
}
```

---

## Environment Variables

| Variable | Description | Default | Accepted Values / Range |
|---|---|---|---|
| `PORT` | Port the service listens on | `8000` | Integer, 1–65535 |
| `CPU_THRESHOLD` | CPU utilization percentage above which the CPU check is marked failed | `90` | Integer, 1–100 |
| `MEMORY_THRESHOLD` | Memory utilization percentage above which the memory check is marked failed | `90` | Integer, 1–100 |
| `EXTERNAL_CHECK_TIMEOUT` | Timeout in seconds for the external reachability check | `5` | Integer, 1–300 |
| `EXTERNAL_CHECK_URL` | URL to probe for external reachability. Omit to disable the external check | _(absent)_ | Valid `http://` or `https://` URL |
| `LOG_LEVEL` | Minimum log level emitted by the logger | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` |

Copy `.env.example` to `.env` and adjust values before starting the service:

```bash
cp .env.example .env
```

If any variable is present but holds an invalid value, the service refuses to start and emits an error message identifying the offending variable and its accepted range.

---

## CI/CD Pipeline

The GitHub Actions workflow at `.github/workflows/ci.yml` runs automatically on every push to any branch and on every pull request targeting `main`.

**Pipeline stages (in order):**

1. **Checkout** — checks out the repository.
2. **Python 3.11 setup** — installs the specified Python version.
3. **Dependency installation** — runs `pip install -r requirements.txt`. Dependencies are cached using a key derived from the hash of `requirements.txt`, so unchanged dependencies are restored from cache rather than re-downloaded.
4. **Lint** — runs `flake8 app/ tests/`. Any style violation fails the pipeline and skips all subsequent stages.
5. **Test** — runs `pytest tests/ --cov=app --cov-fail-under=80`. Any test failure or coverage below 80% fails the pipeline.
6. **Docker build** — builds the Docker image (`docker build -t pulsecheck:ci .`).
7. **Deployment simulation** — emits a deployment success message to stdout.

**How it improves reliability:**

- Linting catches style and syntax issues before they reach review.
- The test suite with coverage enforcement prevents regressions and ensures new code is tested.
- The Docker build step confirms the image builds successfully on every change, not just at release time.
- Caching `requirements.txt`-derived dependencies keeps pipeline runs fast.
- Running on every push (not just `main`) means issues are caught close to when they are introduced.

---

## Terraform Usage

Terraform configuration lives in the `terraform/` directory and supports two deployment targets: local Docker and AWS EC2. Switching between them requires only changing the `deployment_target` variable — no other files need to be modified.

### Prerequisites

- Terraform >= 1.3.0
- For Docker target: Docker daemon running locally
- For AWS target: AWS credentials configured (e.g., via `~/.aws/credentials` or environment variables)

### Initialize

```bash
cd terraform
terraform init
```

### Deploy to local Docker

```bash
terraform apply -var="deployment_target=docker"
```

This provisions a local Docker container named `pulsecheck` running the image specified by `image_name` (default: `pulsecheck:latest`), mapped to `host_port` (default: `8000`).

### Deploy to AWS

```bash
terraform apply -var="deployment_target=aws" -var="aws_region=us-east-1"
```

This provisions an AWS EC2 instance (t3.micro, Amazon Linux 2023) with a security group allowing inbound traffic on `host_port`. The instance user-data script installs Docker and runs the PulseCheck image on first boot.

### View outputs

```bash
terraform output
```

Outputs include `service_url` (the URL of the `/health` endpoint) and `identifier` (the container name or EC2 instance ID).

### Destroy resources

```bash
terraform destroy -var="deployment_target=docker"
```

### Input variables

| Variable | Description | Default |
|---|---|---|
| `image_name` | Docker image to deploy | `pulsecheck:latest` |
| `container_name` | Name for the container or AWS resource | `pulsecheck` |
| `host_port` | Host port mapped to the service | `8000` |
| `deployment_target` | Deployment platform: `"docker"` or `"aws"` | `docker` |
| `aws_region` | AWS region (used when `deployment_target` is `"aws"`) | `us-east-1` |

---

## Design Decisions & Scalability

### FastAPI

FastAPI was chosen as the web framework for several reasons. It is async-native, which means the health endpoint can perform the external URL check concurrently without blocking the event loop. It provides automatic OpenAPI documentation at `/docs` with no extra configuration. Pydantic integration enforces the response schema at the type level, catching contract violations at development time rather than in production. Its performance benchmarks consistently place it among the fastest Python frameworks, which matters for a health endpoint that may be polled frequently by load balancers or monitoring systems.

For scalability, FastAPI's async model means a single process can handle many concurrent health check requests without spawning threads. If higher throughput is needed, multiple Uvicorn workers can be started behind a reverse proxy (e.g., nginx or an AWS ALB) with no code changes.

### Docker Containerization

Packaging PulseCheck as a Docker image ensures the service runs identically across developer laptops, CI runners, and production hosts. The slim Python base image keeps the image small, reducing pull times and attack surface. The non-root `appuser` follows the principle of least privilege. The `HEALTHCHECK` instruction lets Docker (and orchestrators like Kubernetes) automatically restart unhealthy containers without external tooling.

For scalability, the stateless design means any number of container replicas can run behind a load balancer. Configuration is injected entirely through environment variables, so the same image is promoted through environments without rebuilding.

### CI/CD Reliability

The GitHub Actions pipeline enforces a quality gate on every change. Linting runs before tests, so style issues are caught cheaply. Tests run with a coverage floor of 80%, preventing the accumulation of untested code. The Docker build step in CI means image build failures are discovered immediately, not at deployment time. Caching `requirements.txt`-derived dependencies keeps the pipeline fast enough that developers do not bypass it.

As the project grows, the pipeline can be extended with additional stages (e.g., image scanning, integration tests, staging deployment) without restructuring the existing stages.

### Terraform Infrastructure Consistency

Terraform's declarative model means the infrastructure is described as code, reviewed in pull requests, and version-controlled alongside the application. The `deployment_target` variable allows the same configuration to target local Docker for development and AWS for production, eliminating environment-specific configuration drift. `terraform plan` produces a diff of intended changes before they are applied, reducing the risk of unintended modifications.

For scalability, the AWS path can be extended to use ECS, EKS, or Auto Scaling Groups by adding resources to `main.tf` without touching the variable or output files. The provider version constraints (`~> 3.0`, `~> 5.0`) ensure upgrades are deliberate rather than automatic.

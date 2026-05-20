# ---------------------------------------------------------------------------
# Stage 1: build — install dependencies (may pull build tools transiently)
# ---------------------------------------------------------------------------
FROM python:3.11-slim AS builder

WORKDIR /build

# Copy only the dependency manifest first to leverage layer caching.
COPY requirements.txt .

# Install runtime dependencies into an isolated prefix so they can be
# copied cleanly into the final stage without any build-time tooling.
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# ---------------------------------------------------------------------------
# Stage 2: runtime — lean final image with no build-time tools
# ---------------------------------------------------------------------------
FROM python:3.11-slim

# Create a named non-root user and group (Req 8.5).
RUN groupadd --system appuser && useradd --system --gid appuser appuser

WORKDIR /app

# Copy pre-built packages from the builder stage (Req 8.4, 8.6).
COPY --from=builder /install /usr/local

# Copy application source.
COPY app/ ./app/

# Expose the service port; defaults to 8000 (Req 8.2).
ENV PORT=8000
EXPOSE ${PORT}

# Switch to the non-root user before the process starts (Req 8.5).
USER appuser

# Health check — polls /health every 30 s, 5 s timeout, 10 s grace period,
# 3 retries before the container is marked unhealthy (Req 8.3).
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request, os; urllib.request.urlopen('http://localhost:' + os.environ.get('PORT', '8000') + '/health')"

# Start the application via Uvicorn (Req 8.2).
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --log-config /dev/null"]

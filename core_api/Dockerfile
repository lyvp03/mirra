# mirra/core (B3 5-2): one image for core-api and core-worker.
# Build: docker build -t mirra/core core_api

FROM python:3.12-slim-bookworm AS build
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app/core_api
# Dependencies first: this layer changes only with the lock file.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev

FROM python:3.12-slim-bookworm
RUN useradd --system --uid 10001 mirra
WORKDIR /app/core_api
COPY --from=build /app/core_api /app/core_api
COPY alembic.ini ./
COPY migrations ./migrations
ENV PATH=/app/core_api/.venv/bin:$PATH PYTHONUNBUFFERED=1
USER mirra
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]
# FORWARDED_ALLOW_IPS names the reverse proxy, whose X-Forwarded-For gives the client address.
CMD ["uvicorn", "core_api.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]

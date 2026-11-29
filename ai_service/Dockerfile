# mirra/ai (B3 5-2): one image for ai-service and ai-worker.
# Build from the repository root: docker build -f ai_service/Dockerfile -t mirra/ai .

FROM python:3.12-slim-bookworm AS build
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app/ai_service
# Dependencies first: this layer changes only with the lock file.
COPY ai_service/pyproject.toml ai_service/uv.lock ai_service/README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY ai_service/src ./src
RUN uv sync --frozen --no-dev
# On-device pose model for the photo check (UC12.2).
COPY scripts/fetch_models.py /app/scripts/fetch_models.py
RUN python /app/scripts/fetch_models.py

FROM python:3.12-slim-bookworm
# Shared libraries MediaPipe and OpenCV load at run time.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libegl1 libgles2 \
    && rm -rf /var/lib/apt/lists/*
RUN useradd --system --uid 10001 mirra
WORKDIR /app/ai_service
COPY --from=build /app/ai_service /app/ai_service
COPY ai_service/alembic.ini ./
COPY ai_service/migrations ./migrations
ENV PATH=/app/ai_service/.venv/bin:$PATH PYTHONUNBUFFERED=1
USER mirra
EXPOSE 8001
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8001/health', timeout=4)"]
# FORWARDED_ALLOW_IPS names the reverse proxy, whose X-Forwarded-For gives the client address.
CMD ["uvicorn", "ai_service.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8001", "--proxy-headers"]

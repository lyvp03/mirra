"""CF-01: `/health` reports each dependency (B3 5-3)."""

from __future__ import annotations

import asyncio

from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.conftest import build_settings

from core_api.api.health import get_probes


def _use(app: FastAPI, **probes) -> None:
    app.dependency_overrides[get_probes] = lambda: probes


async def _ok() -> None:
    return None


async def _down() -> None:
    raise ConnectionError("refused")


async def _hanging() -> None:
    await asyncio.sleep(30)


def test_cf01_all_up(app: FastAPI, client: TestClient) -> None:
    _use(app, postgres=_ok, redis=_ok)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "checks": {"postgres": "ok", "redis": "ok"}}


def test_cf01_one_down_is_unhealthy(app: FastAPI, client: TestClient) -> None:
    _use(app, postgres=_ok, redis=_down)
    response = client.get("/health")
    assert response.status_code == 503
    assert response.json()["checks"] == {"postgres": "ok", "redis": "down"}


def test_cf01_a_probe_that_hangs_counts_as_down() -> None:
    from core_api.main import create_app

    app = create_app(build_settings(health_timeout_seconds=0.05))
    _use(app, postgres=_hanging)
    with TestClient(app) as client:
        assert client.get("/health").json()["checks"] == {"postgres": "down"}

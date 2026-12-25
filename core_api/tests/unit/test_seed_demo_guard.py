"""ADR 0038: `workers seed-demo` invents orders and reviews, so it refuses a production shop;
ADR 0047: the thesis demo server, which runs with ENV=prod, opts in with `--demo-shop`."""

from __future__ import annotations

import pytest

from core_api.workers import app


class Connected(Exception):
    """Raised instead of opening a database: the guard let the command through."""


def test_seed_demo_refuses_production(monkeypatch: pytest.MonkeyPatch, caplog) -> None:
    def no_database(*_: object) -> None:
        raise AssertionError("seed-demo connected to the database")

    monkeypatch.setenv("ENV", "prod")
    monkeypatch.setattr(app, "create_engine", no_database)

    assert app.main(["seed-demo"]) == 2
    assert "seed-demo is for development only" in caplog.text


def test_seed_demo_runs_in_production_with_demo_shop(monkeypatch: pytest.MonkeyPatch) -> None:
    def connect(*_: object) -> None:
        raise Connected

    monkeypatch.setenv("ENV", "prod")
    monkeypatch.setattr(app, "create_engine", connect)

    with pytest.raises(Connected):
        app.main(["seed-demo", "--demo-shop"])

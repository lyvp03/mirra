"""CF-02: problem+json answers with a B5 code (B5 1-4, 7-1)."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from core_api.core.errors import ERROR_CATALOG, AppError, FieldError

PROBLEM = "application/problem+json"


class Line(BaseModel):
    quantity: int


class Cart(BaseModel):
    lines: list[Line]


@pytest.fixture
def routed(app: FastAPI) -> FastAPI:
    @app.get("/api/v1/stock")
    async def stock() -> None:
        raise AppError(
            "OUT_OF_STOCK",
            "Variant has 0 left",
            [FieldError("lines[0].quantity", "exceeds stock")],
            extensions={"available": 0},
        )

    @app.get("/api/v1/boom")
    async def boom() -> None:
        raise RuntimeError("secret internal detail")

    @app.post("/api/v1/cart")
    async def cart(body: Cart) -> Cart:
        return body

    return app


def test_cf02_an_app_error_becomes_problem_json(routed: FastAPI, client: TestClient) -> None:
    response = client.get("/api/v1/stock")

    assert response.status_code == 409
    assert response.headers["content-type"] == PROBLEM
    assert response.json() == {
        "available": 0,
        "type": "https://mirra.example/errors/out-of-stock",
        "title": "Out of stock",
        "status": 409,
        "code": "OUT_OF_STOCK",
        "detail": "Variant has 0 left",
        "errors": [{"field": "lines[0].quantity", "message": "exceeds stock"}],
    }


def test_cf02_validation_errors_name_the_field(routed: FastAPI, client: TestClient) -> None:
    response = client.post("/api/v1/cart", json={"lines": [{"quantity": "many"}]})

    body = response.json()
    assert (response.status_code, body["code"]) == (422, "VALIDATION_ERROR")
    assert [e["field"] for e in body["errors"]] == ["lines[0].quantity"]


@pytest.mark.parametrize(
    ("method", "path", "status", "code"),
    [
        ("GET", "/api/v1/nowhere", 404, "NOT_FOUND"),
        ("DELETE", "/api/v1/cart", 405, "METHOD_NOT_ALLOWED"),
    ],
)
def test_cf02_routing_errors_have_codes(
    routed: FastAPI, client: TestClient, method: str, path: str, status: int, code: str
) -> None:
    response = client.request(method, path)
    assert (response.status_code, response.json()["code"]) == (status, code)


def test_cf02_an_unexpected_error_says_nothing_inside(routed: FastAPI, client: TestClient) -> None:
    response = client.get("/api/v1/boom")

    assert (response.status_code, response.json()["code"]) == (500, "INTERNAL_ERROR")
    assert "secret" not in response.text


def test_cf02_an_unknown_code_is_a_programming_error() -> None:
    with pytest.raises(ValueError, match="Unknown error code"):
        AppError("NOT_IN_THE_DESIGN")


def test_cf02_the_catalog_covers_the_order_and_account_codes() -> None:
    expected = {
        "EMAIL_TAKEN": 409,
        "LOGIN_TEMPORARILY_LOCKED": 429,
        "INVALID_WARD": 422,
        "ORDER_TOKEN_EXPIRED": 410,
        "PAYMENT_GATEWAY_ERROR": 502,
        "UNKNOWN_SETTING": 404,
    }
    assert {code: ERROR_CATALOG[code][0] for code in expected} == expected

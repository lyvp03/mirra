"""The exported OpenAPI document (docs/api, ADR 0031) matches the routes (shift left).

A route or DTO change without `uv run python ../scripts/export_openapi.py core` fails here, in the
unit run, instead of leaving the thesis appendix and the web's reference out of date.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.conftest import build_settings

from core_api.main import create_app

EXPORT = Path(__file__).resolve().parents[3] / "docs" / "api" / "core-api.openapi.json"


def test_the_exported_document_is_current() -> None:
    document = create_app(build_settings()).openapi()
    document["paths"] = {p: item for p, item in document["paths"].items() if "/dev/" not in p}
    exported = json.loads(EXPORT.read_text(encoding="utf-8"))

    assert sorted(exported["paths"]) == sorted(document["paths"]), (
        "routes changed: run `uv run python ../scripts/export_openapi.py core` in core_api/"
    )
    assert exported == json.loads(json.dumps(document)), (
        "schemas changed: run `uv run python ../scripts/export_openapi.py core` in core_api/"
    )

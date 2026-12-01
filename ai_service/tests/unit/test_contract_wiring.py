"""How the contract tests choose their targets, and what scripts/contract_core.py does without a
running core (docs/plans/c3-agent-on-core.md section 5)."""

from __future__ import annotations

import sys

import pytest

from ai_service.eval.fake_store import FIXTURES_DIR
from tests.catalog_data import faq_id, product_id, variant_id
from tests.conftest import REPO_ROOT
from tests.contract.targets import KEY_VAR, URL_VAR, contract_targets

sys.path.insert(0, str(REPO_ROOT / "scripts"))

import contract_core

BOTH = {URL_VAR: "http://127.0.0.1:8010", KEY_VAR: "k"}


def test_without_a_core_only_the_fake_is_checked() -> None:
    assert (URL_VAR, KEY_VAR) == ("CONTRACT_CORE_URL", "CONTRACT_SERVICE_KEY")
    assert contract_targets({}) == ["fake"]
    assert contract_targets({URL_VAR: "", KEY_VAR: ""}) == ["fake"]


def test_with_a_core_and_its_key_both_are_checked() -> None:
    assert contract_targets(BOTH) == ["fake", "real"]


@pytest.mark.parametrize("missing", [URL_VAR, KEY_VAR])
def test_half_a_configuration_is_an_error_not_a_fake_only_run(missing: str) -> None:
    with pytest.raises(pytest.UsageError, match=missing):
        contract_targets({**BOTH, missing: ""})


def test_the_special_rows_are_those_of_the_fixtures() -> None:
    rows = {change.name: set(change.ids) for change in contract_core.special_rows(FIXTURES_DIR)}

    assert rows["hidden products"] == {product_id("ingrid-blazer")}
    assert rows["try-on switched off"] == {product_id("ophelia-blouse")}  # accessories are already
    assert rows["inactive FAQs"] == {faq_id(active=False, kind="FAQ")}
    sold_out = rows["sold-out variants"]
    assert variant_id("fleur-top", "Kem", "L") in sold_out
    assert variant_id("grace-top", "Trắng", "S") not in sold_out


JUNIT = """<?xml version="1.0" encoding="utf-8"?>
<testsuites><testsuite name="pytest">
<testcase classname="tests.contract.a" name="t[fake]">
  <properties><property name="contract_target" value="fake" /></properties></testcase>
<testcase classname="tests.contract.a" name="t[real]">
  <properties><property name="contract_target" value="real" /></properties></testcase>
<testcase classname="tests.contract.a" name="u[real]">
  <properties><property name="contract_target" value="real" /></properties>
  <failure message="differs">x</failure></testcase>
<testcase classname="tests.contract.a" name="v[real]">
  <properties><property name="contract_target" value="real" /></properties>
  <error message="setup">x</error></testcase>
<testcase classname="tests.contract.a" name="w[real]">
  <properties><property name="contract_target" value="real" /></properties>
  <skipped message="no">x</skipped></testcase>
<testcase classname="tests.contract.a" name="later_milestone" />
</testsuite></testsuites>
"""


def test_only_real_cases_that_passed_count(tmp_path) -> None:
    report = tmp_path / "contract.xml"
    report.write_text(JUNIT, encoding="utf-8")

    assert contract_core.passed_real_cases(report) == 1

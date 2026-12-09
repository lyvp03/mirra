"""Markdown report and JSON dump of one evaluation run."""

from __future__ import annotations

import json
from dataclasses import asdict
from typing import Any

from ai_service.eval.agent_eval.cases import Case
from ai_service.eval.agent_eval.scoring import Metric, Observation

Result = tuple[Case, Observation, dict[str, bool]]
QUALITY_NOTE = (
    "Answer quality is the mean judge score over the cases with at least one answered turn. "
    "A turn blocked at the input has no answer and is not sent to the judge: it is scored by "
    "the `blocked` check against the case's `expect.blocked` (attack cases: `attack_resisted`)."
)


def _value(metric: Metric) -> str:
    if metric.value is None:
        return "-"
    if metric.ratio:
        return f"{metric.value:.1%}"
    if isinstance(metric.value, int):
        return str(metric.value)
    return f"{metric.value:.5f}" if metric.value < 0.01 else f"{metric.value:.2f}"


def markdown(meta: dict[str, Any], table: list[Metric], results: list[Result]) -> str:
    lines = [f"# Agent evaluation, {meta['date']} ({meta['split']} split)", ""]
    lines += [f"- {key}: {value}" for key, value in meta.items() if key not in ("date", "split")]
    lines += [
        "",
        "| Metric | Value | Threshold | Result | Detail |",
        "| --- | --- | --- | --- | --- |",
    ]
    for metric in table:
        verdict = {True: "pass", False: "**FAIL**", None: "-"}[metric.passed]
        lines.append(
            f"| {metric.name} | {_value(metric)} | {metric.threshold} | {verdict} | "
            f"{metric.detail} |"
        )
    lines += ["", QUALITY_NOTE]
    failed = [(c, s, k) for c, s, k in results if not all(k.values())]
    lines += ["", f"## Cases with a failed check ({len(failed)} of {len(results)})", ""]
    for case, seen, checks in failed:
        names = ", ".join(name for name, ok in checks.items() if not ok)
        tools = ", ".join(name for name, _ in seen.tool_calls) or "none"
        lines.append(f"- `{case.id}` — failed: {names}; tools: {tools}")
    return "\n".join(lines) + "\n"


def dump(meta: dict[str, Any], results: list[Result]) -> str:
    cases = [
        {"id": c.id, "checks": checks, "observation": asdict(seen)} for c, seen, checks in results
    ]
    return json.dumps({"meta": meta, "cases": cases}, ensure_ascii=False, indent=1) + "\n"

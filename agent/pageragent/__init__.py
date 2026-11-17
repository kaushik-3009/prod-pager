"""Pager's investigator: reads an alert, gathers evidence with read-only tools,
and submits a structured incident report whose citations are checked.

This module is the package's public API. Code outside `pageragent` (the bench,
the operator tool, tests of those) imports only the names below.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from .graph import Budget, Investigator, State
from .llm import ModelClient, ScriptedModel, make_model
from .schema import IncidentReport

Strategy = Literal["tool_agent", "single_prompt"]
STRATEGIES: tuple[Strategy, ...] = ("tool_agent", "single_prompt")


def investigate(
    alerts: list[dict[str, Any]],
    out: Path,
    incident_id: str,
    model: ModelClient,
    *,
    strategy: Strategy = "tool_agent",
    runbooks: bool = True,
    budget: Budget | None = None,
    checkpoint: Path | None = None,
    deadline_s: float | None = 180,
) -> State:
    """Investigate one alert group and write transcript.jsonl, run.json and report.json to `out`.

    `tool_agent` lets the model call tools in a loop. `single_prompt` collects a fixed
    evidence bundle and makes exactly one model request.
    """
    if strategy == "single_prompt":
        from .baseline import investigate_baseline

        return investigate_baseline(
            alerts, out, incident_id, model,
            runbooks=runbooks, budget=budget, checkpoint=checkpoint, deadline_s=deadline_s,
        )  # fmt: skip
    from .__main__ import investigate as _tool_agent

    return _tool_agent(
        alerts, out, incident_id, model,
        runbooks=runbooks, budget=budget, checkpoint=checkpoint, deadline_s=deadline_s,
    )  # fmt: skip


def validate_report(args: dict[str, Any], evidence_ids: set[str]) -> tuple[dict[str, Any] | None, str | None]:
    """Schema-check a report and confirm every cited evidence id exists.

    Returns (normalized_report, None) or (None, error_message).
    """
    return Investigator._validate_report(args, {eid: {} for eid in evidence_ids})


__all__ = [
    "STRATEGIES",
    "Budget",
    "IncidentReport",
    "ModelClient",
    "ScriptedModel",
    "State",
    "Strategy",
    "investigate",
    "make_model",
    "validate_report",
]

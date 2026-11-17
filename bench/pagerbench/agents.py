"""Agent conditions: which model, strategy and runbook setting investigates each page.

A condition is a plain dict recorded in the run manifest; scoring groups results
by it. `make_agent_fn` turns one into the callable the runner invokes. The agent
package is imported lazily so detection-only runs need neither it nor credentials.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .runner import AgentFn

STRATEGIES = ("tool_agent", "single_prompt")
BACKENDS = ("anthropic", "openrouter")


def _slug(model: str | None) -> str:
    return re.sub(r"[^a-z0-9.]+", "-", (model or "default").lower().rsplit("/", 1)[-1]).strip("-")


def conditions(
    *,
    backend: str,
    models: list[str | None],
    strategies: list[str],
    no_runbooks: bool,
    providers: str | None = None,
    effort: str = "medium",
    max_llm_calls: int = 30,
    deadline_s: float = 180,
) -> list[dict[str, Any]]:
    """Cross models with strategies; `no_runbooks` adds a tool_agent-without-runbooks arm per model."""
    unknown = sorted(set(strategies) - set(STRATEGIES))
    if unknown or not strategies:
        raise ValueError(f"strategies must be a non-empty subset of {STRATEGIES}, got {strategies}")
    arms = [(s, True) for s in strategies] + ([("tool_agent", False)] if no_runbooks else [])
    out = [
        {
            "id": f"{_slug(model)}-{strategy}" + ("" if runbooks else "-no-runbooks"),
            "backend": backend,
            "model": model,
            "providers": providers,
            "effort": effort,
            "strategy": strategy,
            "runbooks": runbooks,
            "max_llm_calls": max_llm_calls,
            "deadline_s": deadline_s,
        }
        for model in models
        for strategy, runbooks in arms
    ]
    ids = [c["id"] for c in out]
    if len(set(ids)) != len(ids):
        raise ValueError(f"duplicate condition ids: {ids}")
    return out


def make_agent_fn(config: dict[str, Any]) -> AgentFn:
    """Build the model client once; return a callable that runs one investigation."""
    from pageragent import Budget, investigate, make_model

    providers = tuple(config["providers"].split(",")) if config.get("providers") else None
    model = make_model(config["backend"], config.get("model"), config.get("effort", "medium"), providers)

    def run(alerts: list[dict[str, Any]], out: Path, incident_id: str) -> dict[str, Any]:
        state = investigate(
            alerts,
            out,
            incident_id,
            model,
            strategy=config["strategy"],
            runbooks=config["runbooks"],
            budget=Budget(max_llm_calls=config["max_llm_calls"]),
            deadline_s=config["deadline_s"],
        )
        report = state["report"]
        return {
            "status": state["status"],
            "model": model.name,
            "root_cause": report["root_cause"] if report else None,
            "remediation": report["remediation"] if report else None,
            "confidence": report["confidence"] if report else None,
            "usage": state["usage"],
            "ttd_s": round((state["finished_at"] or state["started_at"]) - state["started_at"], 1),
        }

    return run

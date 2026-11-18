"""Run one investigation strategy for one alert group and write its outputs.

Outputs in `out`: transcript.jsonl, run.json and, when a report was accepted,
report.json. With a checkpoint, a rerun resumes: the checkpoint stores the
run's identity (alerts, strategy, model, prompt, tools, budget) and the context
of its first request, so a resumed run sends exactly the requests it would have.
"""

from __future__ import annotations

import datetime as dt
import json
from contextlib import ExitStack
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from . import baseline, prompts
from .checkpoint import Checkpoint, digest
from .graph import Budget, Investigator, State, initial_state, model_config
from .llm import ModelClient
from .registry import build_tools, build_tools_for
from .transcript import Transcript

if TYPE_CHECKING:
    from .config import Config

Strategy = Literal["tool_agent", "single_prompt"]
STRATEGIES: tuple[Strategy, ...] = ("tool_agent", "single_prompt")
OUTPUTS = ("transcript.jsonl", "run.json", "report.json")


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
    deadline_s: float | None = 120,
    config: Config | None = None,
) -> State:
    """Investigate one alert group and write transcript.jsonl, run.json and report.json to `out`.

    `tool_agent` lets the model call tools in a loop. `single_prompt` collects a fixed
    evidence bundle and makes exactly one model request.
    """
    if strategy not in STRATEGIES:
        raise ValueError(f"unknown strategy {strategy!r}; want one of {STRATEGIES}")
    budget = budget or Budget()
    tools = build_tools(runbooks=runbooks) if config is None else build_tools_for(config, runbooks=runbooks)
    out.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:
        cp = stack.enter_context(Checkpoint(checkpoint)) if checkpoint else None
        offered = tools if strategy == "tool_agent" else []
        system = prompts.system_prompt(config)
        inv = Investigator(model, offered, system, budget, Transcript(out / "transcript.jsonl"), cp)
        identity = digest(
            [
                alerts,
                strategy,
                runbooks,
                model_config(model),
                inv.system_prompt,
                inv.tool_defs,
                [[t.name, t.input_schema] for t in tools],
                asdict(budget),
            ]
        )
        context = cp.load_run(incident_id, identity) if cp else None
        if context is None and any((out / name).exists() for name in OUTPUTS):
            raise ValueError(f"{out} holds output of another run; resume it with its checkpoint")
        state = initial_state(incident_id, context["first_message"] if context else "")
        with inv.guard(state, deadline_s):
            if context is None:
                now = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
                context = {"first_message": prompts.first_message(alerts, now)}
                if strategy == "single_prompt":
                    context = baseline.collect(inv, tools, alerts, context["first_message"], runbooks)
                if cp:
                    cp.save_run(incident_id, identity, context)
                state["messages"] = [{"role": "user", "content": context["first_message"]}]
            state["evidence"] = context.get("evidence", {})
            state["usage"]["tool_calls"] = len(state["evidence"])
            if strategy == "tool_agent":
                inv.run(state)
            else:
                baseline.answer(inv, state)
    _write_outputs(out, state, model, budget, runbooks, strategy)
    return state


def _write_outputs(
    out: Path, state: State, model: ModelClient, budget: Budget, runbooks: bool, strategy: Strategy
) -> None:
    if state["report"] is not None:
        (out / "report.json").write_text(json.dumps(state["report"], indent=2))
    run = {
        "incident_id": state["incident_id"],
        "model": model.name,
        "status": state["status"],
        "usage": state["usage"],
        "evidence_count": len(state["evidence"]),
        "ttd_s": round((state["finished_at"] or 0) - state["started_at"], 1),
        "budget": asdict(budget),
        "runbooks": runbooks,
        "strategy": strategy,
        "error": state["error"],  # {type, status_code, message} when a model request failed
    }
    (out / "run.json").write_text(json.dumps(run, indent=2))

"""CLI: python -m pageragent investigate --alerts alerts.json --out runs/x/incidents/007-foo/agent"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

from . import graph, prompts
from .llm import DEFAULT_MODEL, AnthropicModel, ModelClient, ScriptedModel
from .registry import build_tools


def investigate(
    alerts: list[dict[str, Any]],
    out: Path,
    incident_id: str,
    model: ModelClient,
    *,
    runbooks: bool = True,
    budget: graph.Budget | None = None,
    checkpoint: Path | None = None,
) -> graph.State:
    out.mkdir(parents=True, exist_ok=True)
    inv = graph.Investigator(
        model=model,
        tools=build_tools(runbooks=runbooks),
        system_prompt=prompts.SYSTEM,
        budget=budget or graph.Budget(),
        transcript=graph.Transcript(out / "transcript.jsonl"),
    )
    msg = prompts.first_message(alerts, dt.datetime.now(dt.UTC).isoformat(timespec="seconds"))
    state = graph.run(inv, incident_id, msg, checkpoint_path=checkpoint)
    if state["report"] is not None:
        (out / "report.json").write_text(json.dumps(state["report"], indent=2))
    run = {
        "incident_id": incident_id,
        "model": model.name,
        "status": state["status"],
        "usage": state["usage"],
        "evidence_count": len(state["evidence"]),
        "ttd_s": round((state["finished_at"] or 0) - state["started_at"], 1),
        "budget": vars(inv.budget),
        "runbooks": runbooks,
    }
    (out / "run.json").write_text(json.dumps(run, indent=2))
    return state


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="pageragent")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("investigate", help="investigate one alert group")
    p.add_argument("--alerts", required=True, help="JSON file: list of Alertmanager alerts")
    p.add_argument("--out", required=True)
    p.add_argument("--incident-id", required=True)
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.add_argument("--effort", default="medium")
    p.add_argument("--replay", help="transcript.jsonl to replay instead of calling a model")
    p.add_argument("--no-runbooks", action="store_true")
    p.add_argument("--max-llm-calls", type=int, default=30)
    p.add_argument("--checkpoint", help="SQLite checkpoint file (resume on rerun)")
    a = ap.parse_args(argv)

    alerts = json.loads(Path(a.alerts).read_text())
    model: ModelClient = (
        ScriptedModel.from_transcript(a.replay) if a.replay else AnthropicModel(a.model, effort=a.effort)
    )
    st = investigate(
        alerts,
        Path(a.out),
        a.incident_id,
        model,
        runbooks=not a.no_runbooks,
        budget=graph.Budget(max_llm_calls=a.max_llm_calls),
        checkpoint=Path(a.checkpoint) if a.checkpoint else None,
    )
    rc = st["report"]["root_cause"] if st["report"] else None
    print(json.dumps({"status": st["status"], "root_cause": rc, "usage": st["usage"]}, indent=2))
    return 0 if st["status"] == "complete" else 1


if __name__ == "__main__":
    sys.exit(main())

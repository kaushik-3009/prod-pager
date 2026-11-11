#!/usr/bin/env python3
"""Summarize persisted campaign artifacts offline; observations may overlap."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

from pagerbench.scoring import _distribution, score_runs


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def events_at(path: Path) -> list[dict[str, Any]] | None:
    try:
        events = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        return events if all(isinstance(event, dict) for event in events) else None
    except (OSError, ValueError):
        return None


def observe(observations: Counter[str], examples: dict[str, list[str]], label: str, incident: str) -> None:
    observations[label] += 1
    refs = examples.setdefault(label, [])
    if len(refs) < 3:
        refs.append(incident)


def analyze(root: Path) -> dict[str, Any]:
    campaign = read_json(root / "campaign.json")
    manifest = read_json(root / "manifest.json")
    if not isinstance(campaign, dict) or not isinstance(manifest, dict):
        raise ValueError("campaign.json and manifest.json are required")
    conditions, specs = campaign.get("conditions"), manifest.get("incidents")
    if not isinstance(conditions, list) or not isinstance(specs, list):
        raise ValueError("invalid campaign conditions or incident plan")
    physical: Counter[str] = Counter()
    for spec in specs:
        name = f"{spec['index']:03d}-{spec['fault_id']}"
        if Path(name).name != name:
            raise ValueError("unsafe incident name")
        result = read_json(root / "physics" / "incidents" / name / "result.json")
        physical[
            str(result.get("status") or "unknown") if isinstance(result, dict) else "unrun_or_missing"
        ] += 1
    output: dict[str, Any] = {
        "planned_physical_incidents": len(specs),
        "physical_statuses": dict(physical),
        "observation_semantics": "Counts are incidents with observed conditions; categories overlap. "
        "Empty telemetry is an observation, not proof of unavailability. Unknown is not zero.",
        "conditions": {},
    }
    for condition in conditions:
        cid = condition["id"]
        if not isinstance(cid, str) or Path(cid).name != cid or cid in {".", ".."}:
            raise ValueError("unsafe condition id")
        directory = root / "conditions" / cid
        if not (directory / "manifest.json").is_file():
            output["conditions"][cid] = {"status": "missing_manifest", "planned": len(specs)}
            continue
        rows = score_runs([directory])["incidents"]
        statuses: Counter[str] = Counter()
        condition_physical: Counter[str] = Counter()
        observations: Counter[str] = Counter()
        examples: dict[str, list[str]] = {}
        activity: dict[str, list[int]] = {
            "recorded_read_tool_results": [],
            "recorded_report_submissions": [],
            "nonreplayed_parsed_llm_responses": [],
            "recorded_request_attempt_intents": [],
        }
        activity_unknown = 0

        for row in rows:
            name = row["incident"]
            condition_physical[str(row["status"])] += 1
            statuses[str(row["agent_status"] or "unknown_or_not_recorded")] += 1
            d = directory / "incidents" / name
            report_path = d / "agent" / "report.json"
            if report_path.exists() and read_json(report_path) is None:
                observe(observations, examples, "report_unreadable", name)
            if row["report_present"] and not row["schema_valid"]:
                observe(observations, examples, "invalid_schema", name)
            if row["citations_valid"] is False:
                observe(observations, examples, "invalid_citations", name)
            if row["field_service_primary"] is False:
                observe(observations, examples, "valid_report_wrong_service", name)
            if row["field_mechanism"] is False:
                observe(observations, examples, "valid_report_wrong_mechanism", name)
            result = read_json(d / "result.json")
            agent = result.get("agent") if isinstance(result, dict) else None
            agent = agent if isinstance(agent, dict) else {}
            events = events_at(d / "agent" / "transcript.jsonl")
            if row.get("invocation_observed"):
                if events is None:
                    activity_unknown += 1
                else:
                    activity["recorded_read_tool_results"].append(
                        sum(e.get("kind") == "tool" for e in events)
                    )
                    activity["recorded_report_submissions"].append(
                        sum(e.get("kind") == "report_attempt" for e in events)
                    )
                    activity["nonreplayed_parsed_llm_responses"].append(
                        sum(e.get("kind") == "llm" and not e.get("replayed") for e in events)
                    )
                    activity["recorded_request_attempt_intents"].append(
                        sum(e.get("kind") == "request_attempt" for e in events)
                    )
            if events is None:
                label = (
                    "transcript_missing_after_observed_invocation"
                    if row.get("invocation_observed")
                    else "transcript_missing_without_observed_invocation"
                )
                observe(observations, examples, label, name)
                events = []
            rejected = [e for e in events if e.get("kind") == "report_attempt" and e.get("ok") is False]
            errors = [str(event.get("error") or "") for event in rejected]
            if any("cited evidence ids that do not exist" in error for error in errors):
                observe(observations, examples, "rejected_submission_invalid_citations", name)
            if any(error and "cited evidence ids that do not exist" not in error for error in errors):
                observe(observations, examples, "rejected_submission_invalid_schema", name)
            if any(not error for error in errors):
                observe(observations, examples, "rejected_submission_reason_unknown", name)
            recorded_reasons = [str(agent.get("error") or ""), str(agent.get("status") or "")]
            recorded_reasons.extend(
                str(e.get(key) or "")
                for e in events
                if e.get("kind") in {"request_failed", "finish", "budget"}
                for key in ("reason", "error")
            )
            reason_text = " ".join(recorded_reasons).lower()
            for label, matches in {
                "deadline": ("deadline_exceeded", "deadline exceeded", "deadline"),
                "budget_exhaustion": (
                    "budget_exhausted",
                    "budget exhausted",
                    "cost reservation exceeds",
                    "llm_calls",
                ),
                "provider_429": ("http 429", "status 429"),
                "provider_rate_limit_other": ("rate limit", "rate_limit"),
                "request_envelope_limit": ("request envelope", "serialized payload exceeds"),
            }.items():
                if any(match in reason_text for match in matches):
                    observe(observations, examples, label, name)
            tools = [e for e in events if e.get("kind") == "tool"]
            if any(e.get("ok") is False for e in tools):
                observe(observations, examples, "tool_error", name)
            empty_prom = sum(
                e.get("name") in {"promql_instant", "promql_range"}
                and e.get("ok") is True
                and str(e.get("text") or "").strip().lower() == "no series"
                for e in tools
            )
            empty_logs = sum(
                e.get("name") == "logs_search"
                and e.get("ok") is True
                and str(e.get("text") or "").lower().startswith("no log lines")
                for e in tools
            )
            if empty_prom >= 2:
                observe(observations, examples, "repeated_empty_promql", name)
            if empty_logs >= 2:
                observe(observations, examples, "repeated_empty_logs", name)
        output["conditions"][cid] = {
            "planned": len(rows),
            "observation_denominator": len(rows),
            "expected_agent_attempts": sum(
                row["status"] == "detected" and bool(row.get("agent_expected")) for row in rows
            ),
            "observed_agent_invocations": sum(bool(row.get("invocation_observed")) for row in rows),
            "activity": {
                "cohort": "observed agent invocations; unreadable or missing transcripts excluded",
                "definitions": {
                    "recorded_read_tool_results": "completed recorded tool result events",
                    "recorded_report_submissions": "recorded report_attempt events, including rejections",
                    "nonreplayed_parsed_llm_responses": "recorded llm events excluding cached replays",
                    "recorded_request_attempt_intents": (
                        "journal/client intents; may fail before network or billing"
                    ),
                },
                "unknown_transcripts": activity_unknown,
                "distributions": {key: _distribution(values) for key, values in activity.items()},
            },
            "physical_statuses": dict(condition_physical),
            "agent_statuses": dict(statuses),
            "valid_report_service_comparable": sum(row["field_service_primary"] is not None for row in rows),
            "valid_report_mechanism_comparable": sum(row["field_mechanism"] is not None for row in rows),
            "citations_unknown": sum(row["citations_valid"] is None for row in rows),
            "observations": dict(observations),
            "example_incidents": examples,
        }
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path)
    parser.add_argument("--out", type=Path, help="new output file; refuses overwrite")
    args = parser.parse_args()
    report = json.dumps(analyze(args.campaign), indent=2, sort_keys=True) + "\n"
    if args.out:
        with args.out.open("x") as output:
            output.write(report)
    else:
        print(report, end="")


if __name__ == "__main__":
    main()

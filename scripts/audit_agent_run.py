#!/usr/bin/env python3
"""Audit incident artifacts without reading benchmark ground truth."""

import argparse
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path

from pageragent.graph import Investigator


def read_json(path, failures):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        failures.append(f"{path.name}: {exc}")
        return None


def audit(incident, expected_providers=None):
    failures = []
    result = read_json(incident / "result.json", failures)
    agent_dir = incident / "agent"
    run = read_json(agent_dir / "run.json", failures)
    report = read_json(agent_dir / "report.json", failures)
    events = []
    try:
        for number, line in enumerate((agent_dir / "transcript.jsonl").read_text().splitlines(), 1):
            try:
                events.append(json.loads(line))
            except ValueError as exc:
                failures.append(f"transcript line {number}: {exc}")
    except OSError as exc:
        failures.append(f"transcript: {exc}")
    evidence = {e["evidence_id"]: {} for e in events if e.get("kind") == "tool" and e.get("evidence_id")}
    valid = False
    if report is not None:
        validated, error = Investigator._validate_report(report, evidence)
        valid = validated is not None
        if error:
            failures.append(f"report validation: {error}")
    calls = [e for e in events if e.get("kind") == "llm"]
    if not calls:
        failures.append("no recorded LLM responses")
    costs, providers = [], []
    for i, event in enumerate(calls, 1):
        response = event.get("response") or {}
        provider = response.get("provider")
        providers.append(provider)
        if not provider:
            failures.append(f"LLM call {i}: provider missing")
        elif expected_providers and provider.casefold() not in expected_providers:
            failures.append(
                f"LLM call {i}: provider {provider!r} does not match {sorted(expected_providers)}"
            )
        cost = (response.get("usage") or {}).get("cost_usd")
        try:
            if cost is None:
                raise ValueError("missing")
            value = Decimal(str(cost))
            if not value.is_finite() or value < 0:
                raise ValueError("invalid")
            costs.append(value)
        except (ValueError, InvalidOperation):
            failures.append(f"LLM call {i}: cost missing or invalid")
    if result and result.get("status") != "detected":
        failures.append(f"incident status: {result.get('status')}")
    if result and result.get("revert_error"):
        failures.append(f"revert: {result['revert_error']}")
    if result and (result.get("agent") or {}).get("status") != "complete":
        failures.append(f"agent result: {result.get('agent')}")
    if run and run.get("status") != "complete":
        failures.append(f"agent run status: {run.get('status')}")
    for e in events:
        if e.get("kind") == "tool" and not e.get("ok"):
            failures.append(f"tool {e.get('evidence_id')} {e.get('name')}: {e.get('text')}")
        if e.get("kind") == "report_attempt" and not e.get("ok"):
            failures.append(f"report attempt {e.get('attempt')}: {e.get('error')}")
    return {
        "incident": incident.name,
        "incident_status": result.get("status") if result else None,
        "agent_status": run.get("status") if run else None,
        "report_valid_and_cited": valid,
        "llm_calls": len(calls),
        "providers_per_call": providers,
        "cost_usd": str(sum(costs, Decimal(0))) if calls and len(costs) == len(calls) else None,
        "usage": run.get("usage") if run else None,
        "wall_time_s": run.get("ttd_s") if run else None,
        "failures": failures,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("run_dir", type=Path)
    args = parser.parse_args()
    incident_dir = args.run_dir / "incidents"
    manifest_failures = []
    manifest = read_json(args.run_dir / "manifest.json", manifest_failures) or {}
    configured = ((manifest.get("args") or {}).get("agent") or {}).get("providers")
    expected_providers = (
        {p.strip().casefold() for p in configured.split(",") if p.strip()} if configured else set()
    )
    dirs = [path for path in sorted(incident_dir.iterdir()) if path.is_dir()] if incident_dir.is_dir() else []
    incidents = [audit(path, expected_providers) for path in dirs]
    present = {path.name for path in dirs}
    unrun = [
        {"incident": f"{spec['index']:03d}-{spec['fault_id']}", "status": "unrun"}
        for spec in manifest.get("incidents", [])
        if f"{spec['index']:03d}-{spec['fault_id']}" not in present
    ]
    print(
        json.dumps({"incidents": incidents, "unrun": unrun, "manifest_failures": manifest_failures}, indent=2)
    )


if __name__ == "__main__":
    main()

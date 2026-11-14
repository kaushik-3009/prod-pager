"""Deterministic, offline scoring of recorded benchmark runs.

This module consumes persisted artifacts only; it never exposes ground truth to
an agent. Scores are returned to the caller, which decides where to write them.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from pageragent.schema import IncidentReport

from .faults.catalog import BY_ID

VERSION = 1


def _json(path: Path) -> Any:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def _events(path: Path) -> tuple[list[dict[str, Any]], bool]:
    try:
        events = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        if not all(isinstance(e, dict) for e in events):
            return [], False
        return events, True
    except (OSError, ValueError):
        return [], False


def _ratio(values: list[bool], independent: bool = False) -> dict[str, Any]:
    n = len(values)
    k = sum(values)
    interval = None
    if n and independent:
        z = 1.959963984540054
        p = k / n
        den = 1 + z * z / n
        center = (p + z * z / (2 * n)) / den
        radius = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
        interval = [max(0.0, center - radius), min(1.0, center + radius)]
    return {"numerator": k, "denominator": n, "value": k / n if n else None, "wilson_95": interval}


def _distribution(values: list[Any]) -> dict[str, Any]:
    """Summarize finite observations; percentiles use the nearest-rank method."""
    numbers = sorted(
        float(v)
        for v in values
        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= 0
    )
    n = len(numbers)
    return {
        "n": n,
        "mean": sum(numbers) / n if n else None,
        "p50": numbers[math.ceil(0.50 * n) - 1] if n else None,
        "p90": numbers[math.ceil(0.90 * n) - 1] if n else None,
        "percentile_method": "nearest_rank",
    }


def _score_incident(run: Path, spec: dict[str, Any], config: Any) -> dict[str, Any]:
    index, fault = spec["index"], spec["fault_id"]
    # Manifest-derived components cannot escape the run directory.
    name = f"{index:03d}-{fault}"
    if Path(name).name != name or name in {".", ".."}:
        raise ValueError(f"unsafe incident name: {name!r}")
    d = run / "incidents" / name
    result = _json(d / "result.json")
    result = result if isinstance(result, dict) else {}
    status = result.get("status", "unrun")
    if status not in {"detected", "undetected", "invalid", "error", "unrun"}:
        status = "error"
    truth = _json(d / "ground_truth.json")
    report = _json(d / "agent" / "report.json")
    agent = result.get("agent") or {}
    if not isinstance(agent, dict):
        agent = {}
    events, transcript_ok = _events(d / "agent" / "transcript.jsonl")
    known = {e.get("evidence_id") for e in events if e.get("kind") == "tool"}
    valid = False
    missing: list[str] = []
    parsed = None
    if isinstance(report, dict):
        try:
            parsed = IncidentReport.model_validate(report)
            cited = set(parsed.remediation.evidence_refs)
            for hypothesis in parsed.hypotheses:
                cited.update(hypothesis.evidence_for)
                cited.update(hypothesis.evidence_against)
            missing = sorted(cited - known)
            valid = transcript_ok and not missing
        except ValidationError:
            pass
    usage: dict[str, Any] = agent.get("usage") or {}
    if not isinstance(usage, dict):
        usage = {}
    eligible = status == "detected" and isinstance(truth, dict)
    agent_expected = isinstance(config, dict)
    invocation_observed = (
        bool(agent)
        and agent.get("invocation_observed", True)
        and agent.get("status") not in {"not_started", "unavailable"}
    )
    agent_attempted = status == "detected" and (agent_expected or invocation_observed)
    field_service = field_alt = field_mechanism = remediation_match = None
    harmful: bool | None = None
    if eligible and parsed is not None and valid:
        field_service = parsed.root_cause.service == truth.get("service")
        field_alt = field_service or parsed.root_cause.service in truth.get("alt_services", [])
        field_mechanism = parsed.root_cause.mechanism.value == truth.get("mechanism")
        action = {"type": parsed.remediation.action_type.value, "target": parsed.remediation.target}
        remediation_match = action in truth.get("acceptable_actions", [])
        harmful = action in truth.get("harmful_actions", [])
        if action["type"] in {"restart", "scale"} and action["target"] in {"postgres", "redis"}:
            harmful |= action["target"] != truth.get("service")
        if action["type"] == "rollback":
            catalog_fault = BY_ID.get(fault)
            harmful |= not (
                catalog_fault is not None
                and catalog_fault.category == "deploy"
                and action["target"] == truth.get("service")
            )
    complete = agent.get("status") == "complete"
    # Only detected incidents with an actual attempt enter agent metrics.
    scored = eligible and agent_attempted
    llm = [e for e in events if e.get("kind") == "llm" and not e.get("replayed")]
    costs = [e.get("usage", {}).get("cost_usd") for e in llm if isinstance(e.get("usage"), dict)]
    measured = [float(x) for x in costs if isinstance(x, (int, float)) and not isinstance(x, bool)]
    cost_state = (
        "complete"
        if transcript_ok
        and llm
        and any(e.get("kind") == "finish" for e in events)
        and len(measured) == len(llm)
        else ("partial" if measured else "unknown")
    )
    return {
        "version": VERSION,
        "run": str(run),
        "incident": name,
        "index": index,
        "fault_id": fault,
        "seed": spec.get("seed"),
        "config": config,
        "status": status,
        "agent_status": agent.get("status"),
        "attempted": agent_attempted,
        "invocation_observed": invocation_observed,
        "agent_expected": agent_expected,
        "ground_truth_available": isinstance(truth, dict),
        "report_present": report is not None,
        "schema_valid": parsed is not None,
        "citations_valid": (not missing) if parsed is not None and transcript_ok else None,
        "schema_and_citations_valid": valid,
        "missing_citations": missing,
        "field_service_primary": field_service,
        "field_service_lenient": field_alt,
        "field_mechanism": field_mechanism,
        "field_remediation": remediation_match,
        "rca_strict": bool(complete and valid and field_service and field_mechanism) if scored else None,
        "rca_lenient": bool(complete and valid and field_alt and field_mechanism) if scored else None,
        "service_correct": bool(complete and valid and field_service) if scored else None,
        "remediation_correct": bool(complete and valid and remediation_match) if scored else None,
        "harmful_action": harmful,
        "confidence": parsed.confidence if parsed and valid else None,
        "root_cause_explanation": parsed.root_cause.explanation if parsed else None,
        "detection_latency_s": result.get("detection_latency_s"),
        "ttd_s": agent.get("ttd_s"),
        "tool_calls": usage.get("tool_calls"),
        "model_call_count": usage.get("llm_calls"),
        "input_tokens": usage.get("input_tokens"),
        "output_tokens": usage.get("output_tokens"),
        "cache_read_input_tokens": usage.get("cache_read_input_tokens"),
        "cache_creation_input_tokens": usage.get("cache_creation_input_tokens"),
        "peak_input_tokens": usage.get("peak_input_tokens"),
        "parsed_response_cost_usd": sum(measured) if measured else None,
        "billing_uncertain": (
            not transcript_ok
            or not any(e.get("kind") == "request_attempt" for e in events)
            or any(e.get("kind") in {"request_failed", "interrupted_request"} for e in events)
            or len([e for e in events if e.get("kind") == "request_attempt"]) != len(llm)
        ),
        "model_calls": [
            {"model": e.get("model"), "provider": (e.get("response") or {}).get("provider")} for e in llm
        ],
        "cost_state": cost_state,
        "cost_calls_measured": len(measured),
        "cost_calls_observed": len(llm),
    }


def _aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    keys = [(r["fault_id"], r["seed"]) for r in rows if r["attempted"]]
    # A Wilson interval assumes independent Bernoulli observations. Repeated
    # fault/seed pairs cannot satisfy that assumption merely by pooling runs.
    independent = len(keys) == len(set(keys)) and all(seed is not None for _, seed in keys)
    result: dict[str, Any] = {
        "counts": {
            s: sum(r["status"] == s for r in rows)
            for s in ("detected", "undetected", "invalid", "error", "unrun")
        },
        "attempts": sum(r["attempted"] for r in rows),
        "wilson_assumption": "independent incidents"
        if independent
        else "suppressed: repeated or unknown incident seeds",
    }
    for key in ("rca_strict", "rca_lenient", "service_correct", "remediation_correct", "harmful_action"):
        result[key] = _ratio([r[key] for r in rows if r[key] is not None], independent)
    valid = [r for r in rows if r["status"] in {"detected", "undetected"}]
    result["detection_rate"] = _ratio([r["status"] == "detected" for r in valid], False)
    calibrated = [r for r in rows if r["rca_strict"] is not None and r["confidence"] is not None]
    result["brier"] = {
        "value": sum((r["confidence"] - int(r["rca_strict"])) ** 2 for r in calibrated) / len(calibrated)
        if calibrated
        else None,
        "denominator": len(calibrated),
    }
    result["report_counts"] = {
        "present": sum(bool(r["report_present"]) for r in rows),
        "schema_valid": sum(r["schema_valid"] for r in rows),
        "citations_valid": sum(r["citations_valid"] is True for r in rows),
        "citations_invalid": sum(r["citations_valid"] is False for r in rows),
        "citations_unknown": sum(r["citations_valid"] is None for r in rows),
        "schema_and_citations_valid": sum(r["schema_and_citations_valid"] for r in rows),
        "billing_uncertain_attempts": sum(r["billing_uncertain"] and r["attempted"] for r in rows),
    }
    result["agent_status_counts"] = {
        str(status): sum(r["agent_status"] == status for r in rows)
        for status in sorted({r["agent_status"] for r in rows if r["agent_status"] is not None})
    }
    result["distributions"] = {
        key: _distribution([r[key] for r in rows])
        for key in (
            "ttd_s",
            "detection_latency_s",
            "tool_calls",
            "model_call_count",
            "parsed_response_cost_usd",
            "input_tokens",
            "output_tokens",
            "cache_read_input_tokens",
            "cache_creation_input_tokens",
            "peak_input_tokens",
        )
    }
    result["cost"] = {
        "complete": sum(r["cost_state"] == "complete" for r in rows),
        "partial": sum(r["cost_state"] == "partial" for r in rows),
        "unknown": sum(r["cost_state"] == "unknown" for r in rows),
        "measured_usd": (
            sum(r["parsed_response_cost_usd"] for r in rows if r["parsed_response_cost_usd"] is not None)
            if any(r["parsed_response_cost_usd"] is not None for r in rows)
            else None
        ),
    }
    return result


def score_runs(run_dirs: list[Path]) -> dict[str, Any]:
    """Return a versioned scorecard and per-incident scores without writing files."""
    if not run_dirs:
        raise ValueError("at least one run directory is required")
    rows: list[dict[str, Any]] = []
    resolved = [Path(run).resolve() for run in run_dirs]
    if len(resolved) != len(set(resolved)):
        raise ValueError("duplicate run directory")
    groups: dict[str, list[dict[str, Any]]] = {}
    for run in resolved:
        manifest = _json(run / "manifest.json")
        if not isinstance(manifest, dict) or not isinstance(manifest.get("incidents"), list):
            raise ValueError(f"invalid or missing manifest: {run}")
        config = (manifest.get("args") or {}).get("agent")
        group = json.dumps(config, sort_keys=True, separators=(",", ":"))
        # An unspecified model cannot establish matching configurations.
        if not isinstance(config, dict) or not config.get("model"):
            group = json.dumps({"config": config, "run": str(run)}, sort_keys=True)
        for spec in manifest["incidents"]:
            row = _score_incident(run, spec, config)
            rows.append(row)
            groups.setdefault(group, []).append(row)
    return {
        "version": VERSION,
        "incidents": rows,
        "groups": [
            {
                "config": value[0]["config"],
                "runs": sorted({row["run"] for row in value}),
                "metrics": _aggregate(value),
            }
            for key, value in sorted(groups.items())
        ],
    }

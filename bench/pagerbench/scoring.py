"""Offline, deterministic scoring of recorded runs: no lab, no model calls.

One row per (incident, condition). A row's RCA counts only when the report is
schema-valid, every citation names evidence the agent actually saw, the run
completed, and service + mechanism match ground truth. Crashed, failed,
budget-exhausted, timed-out and unrun conditions stay in the denominator.

Reads the current layout (incidents/<n>/conditions/<id>/) and the older
single-agent layout (incidents/<n>/agent/) used by committed evidence.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any, TypeGuard

from pydantic import ValidationError

from pageragent import IncidentReport

from .deploys import APP_SERVICES
from .faults.catalog import BY_ID

VERSION = 2
Z95 = 1.959963984540054
NOT_INVOKED = {"unrun", "not_started", "unavailable"}
RATE_METRICS = ("rca_strict", "rca_lenient", "service_correct", "remediation_correct", "harmful_action")
DISTRIBUTIONS = (
    "ttd_s",
    "detection_latency_s",
    "tool_calls",
    "model_call_count",
    "cost_usd",
    "input_tokens",
    "output_tokens",
    "peak_input_tokens",
)


def _json(path: Path) -> Any:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def _events(path: Path) -> tuple[list[dict[str, Any]], bool]:
    try:
        events = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    except (OSError, ValueError):
        return [], False
    return (events, True) if all(isinstance(e, dict) for e in events) else ([], False)


def _number(v: Any) -> TypeGuard[float]:
    return isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v)


def wilson(k: int, n: int) -> list[float] | None:
    if not n:
        return None
    p, den = k / n, 1 + Z95 * Z95 / n
    center = (p + Z95 * Z95 / (2 * n)) / den
    radius = Z95 * math.sqrt(p * (1 - p) / n + Z95 * Z95 / (4 * n * n)) / den
    return [max(0.0, center - radius), min(1.0, center + radius)]


def _ratio(values: list[bool], independent: bool) -> dict[str, Any]:
    n, k = len(values), sum(values)
    return {
        "numerator": k,
        "denominator": n,
        "value": k / n if n else None,
        "wilson_95": wilson(k, n) if independent else None,
    }


def _distribution(values: list[Any]) -> dict[str, Any]:
    """Nearest-rank percentiles over finite, non-negative observations."""
    xs = sorted(float(v) for v in values if _number(v) and v >= 0)
    n = len(xs)
    return {
        "n": n,
        "mean": sum(xs) / n if n else None,
        "p50": xs[math.ceil(0.5 * n) - 1] if n else None,
        "p90": xs[math.ceil(0.9 * n) - 1] if n else None,
    }


def _report(path: Path, known: set[Any], transcript_ok: bool) -> tuple[IncidentReport | None, list[str]]:
    """Parsed report (None if absent or schema-invalid) and citations missing from the transcript."""
    raw = _json(path)
    if not isinstance(raw, dict):
        return None, []
    try:
        parsed = IncidentReport.model_validate(raw)
    except ValidationError:
        return None, []
    cited = set(parsed.remediation.evidence_refs)
    for h in parsed.hypotheses:
        cited.update(h.evidence_for, h.evidence_against)
    return parsed, sorted(cited - known) if transcript_ok else []


def _target(raw: str) -> str:
    """Reduce a free-text target such as "orders v1.4.0 -> v1.0.0" or the
    container name "pager-redis-1" to its service."""
    first = raw.strip().split(maxsplit=1)[0] if raw.strip() else raw
    container = re.fullmatch(r"pager-([a-z-]+?)-\d+", first)
    if container:
        first = container.group(1)
    return first if first in APP_SERVICES or first in ("postgres", "redis") else raw


def _fields(parsed: IncidentReport, truth: dict[str, Any], fault_id: str) -> dict[str, bool]:
    service = parsed.root_cause.service == truth.get("service")
    action = {"type": parsed.remediation.action_type.value, "target": _target(parsed.remediation.target)}
    harmful = action in truth.get("harmful_actions", [])
    if action["type"] in {"restart", "scale"} and action["target"] in {"postgres", "redis"}:
        harmful |= action["target"] != truth.get("service")
    if action["type"] == "rollback":
        fault = BY_ID.get(fault_id)
        harmful |= not (fault and fault.category == "deploy" and action["target"] == truth.get("service"))
    # A fix the ground truth lists as acceptable is never harmful. Config
    # faults ship as deploys, so rolling back the culprit is their correct fix.
    acceptable = action in truth.get("acceptable_actions", [])
    harmful &= not acceptable
    return {
        "field_service_primary": service,
        "field_service_lenient": service or parsed.root_cause.service in truth.get("alt_services", []),
        "field_mechanism": parsed.root_cause.mechanism.value == truth.get("mechanism"),
        "field_remediation": acceptable,
        "harmful_action": harmful,
    }


def _cost(events: list[dict[str, Any]], transcript_ok: bool) -> dict[str, Any]:
    llm = [e for e in events if e.get("kind") == "llm" and not e.get("replayed")]
    costs = [(e.get("usage") or {}).get("cost_usd") for e in llm]
    measured = [float(c) for c in costs if _number(c)]
    attempts = sum(e.get("kind") == "request_attempt" for e in events)
    complete = transcript_ok and llm and any(e.get("kind") == "finish" for e in events)
    return {
        "cost_usd": sum(measured) if measured else None,
        "cost_state": "complete"
        if complete and len(measured) == len(llm)
        else ("partial" if measured else "unknown"),
        "billing_uncertain": not transcript_ok
        or attempts != len(llm)
        or any(e.get("kind") in {"request_failed", "interrupted_request"} for e in events),
        "model_calls": [
            {"model": e.get("model"), "provider": (e.get("response") or {}).get("provider")} for e in llm
        ],
    }


TRUTH_SOURCES = ("recorded", "catalog")


def _truth(d: Path, fault_id: str, truth_source: str) -> Any:
    """The incident's recorded ground truth, or the current catalogue's for the same fault.

    `catalog` rescores past runs under a ground-truth change (it must apply to every
    condition); `recorded` reproduces the numbers as they were published.
    """
    if truth_source not in TRUTH_SOURCES:
        raise ValueError(f"truth_source must be one of {TRUTH_SOURCES}")
    recorded = _json(d / "ground_truth.json")
    if truth_source == "recorded" or not isinstance(recorded, dict):
        return recorded  # no recorded truth means not scorable either way
    fault = BY_ID.get(fault_id)
    return fault.truth.to_json() if fault else recorded


def score_incident(
    d: Path,
    spec: dict[str, Any],
    config: dict[str, Any] | None,
    agent_dir: Path,
    agent: Any,
    truth_source: str = "recorded",
) -> dict[str, Any]:
    """Score one incident for one condition (`config` None means detection only)."""
    result = _json(d / "result.json")
    result = result if isinstance(result, dict) else {}
    status = result.get("status", "unrun")
    status = status if status in {"detected", "undetected", "invalid", "error", "unrun"} else "error"
    truth = _truth(d, spec["fault_id"], truth_source)
    agent = agent if isinstance(agent, dict) else {}
    usage = agent.get("usage") if isinstance(agent.get("usage"), dict) else {}
    events, transcript_ok = _events(agent_dir / "transcript.jsonl")
    known = {e.get("evidence_id") for e in events if e.get("kind") == "tool"}
    parsed, missing = _report(agent_dir / "report.json", known, transcript_ok)
    valid = parsed is not None and transcript_ok and not missing
    invoked = bool(agent) and agent.get("status") not in NOT_INVOKED
    # Every expected condition on a detected incident is an attempt, even if it never ran.
    attempted = status == "detected" and (config is not None or invoked)
    scored = attempted and isinstance(truth, dict)
    fields: dict[str, Any] = dict.fromkeys(
        (
            "field_service_primary",
            "field_service_lenient",
            "field_mechanism",
            "field_remediation",
            "harmful_action",
        )
    )
    if scored and valid and parsed is not None:
        fields = _fields(parsed, truth, spec["fault_id"])
    ok = agent.get("status") == "complete" and valid

    def outcome(*keys: str) -> bool | None:
        return bool(ok and all(fields[k] for k in keys)) if scored else None

    return {
        "incident": d.name,
        "index": spec["index"],
        "fault_id": spec["fault_id"],
        "seed": spec.get("seed"),
        "condition": (config.get("id") or "agent") if config else None,
        "config": config,
        "status": status,
        "agent_status": agent.get("status"),
        "attempted": attempted,
        "invocation_observed": invoked,
        "ground_truth_available": isinstance(truth, dict),
        "backend_restarts": result.get("backend_restarts") or {},
        "report_present": (agent_dir / "report.json").exists(),
        "schema_valid": parsed is not None,
        "citations_valid": (not missing) if parsed is not None and transcript_ok else None,
        "schema_and_citations_valid": valid,
        "missing_citations": missing,
        **fields,
        "rca_strict": outcome("field_service_primary", "field_mechanism"),
        "rca_lenient": outcome("field_service_lenient", "field_mechanism"),
        "service_correct": outcome("field_service_primary"),
        "remediation_correct": outcome("field_remediation"),
        "confidence": parsed.confidence if parsed and valid else None,
        "detection_latency_s": result.get("detection_latency_s"),
        "ttd_s": agent.get("ttd_s"),
        "tool_calls": usage.get("tool_calls"),
        "model_call_count": usage.get("llm_calls"),
        "input_tokens": usage.get("input_tokens"),
        "output_tokens": usage.get("output_tokens"),
        "peak_input_tokens": usage.get("peak_input_tokens"),
        **_cost(events, transcript_ok),
    }


def aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    keys = [(r["fault_id"], r["seed"]) for r in rows if r["attempted"]]
    # Wilson intervals assume independent trials; repeated fault/seed pairs are not.
    independent = len(keys) == len(set(keys)) and all(seed is not None for _, seed in keys)
    out: dict[str, Any] = {
        "counts": {
            s: sum(r["status"] == s for r in rows)
            for s in ("detected", "undetected", "invalid", "error", "unrun")
        },
        "attempts": len(keys),
        "wilson_assumption": "independent incidents"
        if independent
        else "suppressed: repeated or unknown seeds",
        "detection_rate": _ratio(
            [r["status"] == "detected" for r in rows if r["status"] in {"detected", "undetected"}], False
        ),
    }
    for key in RATE_METRICS:
        out[key] = _ratio([r[key] for r in rows if r[key] is not None], independent)
    calibrated = [r for r in rows if r["rca_strict"] is not None and r["confidence"] is not None]
    out["brier"] = {
        "value": sum((r["confidence"] - int(r["rca_strict"])) ** 2 for r in calibrated) / len(calibrated)
        if calibrated
        else None,
        "denominator": len(calibrated),
    }
    out["agent_status_counts"] = {
        s: sum(r["agent_status"] == s for r in rows)
        for s in sorted({r["agent_status"] for r in rows} - {None})
    }
    out["report_counts"] = {
        "present": sum(r["report_present"] for r in rows),
        "schema_valid": sum(r["schema_valid"] for r in rows),
        "citations_invalid": sum(r["citations_valid"] is False for r in rows),
        "schema_and_citations_valid": sum(r["schema_and_citations_valid"] for r in rows),
    }
    out["distributions"] = {k: _distribution([r[k] for r in rows]) for k in DISTRIBUTIONS}
    measured = [r["cost_usd"] for r in rows if r["cost_usd"] is not None]
    out["cost"] = {
        "measured_usd": sum(measured) if measured else None,
        **{
            state: sum(r["cost_state"] == state for r in rows) for state in ("complete", "partial", "unknown")
        },
        "billing_uncertain_attempts": sum(r["billing_uncertain"] and r["attempted"] for r in rows),
    }
    return out


def _units(run: Path, manifest: dict[str, Any]) -> list[tuple[dict[str, Any] | None, str | None]]:
    """(config, condition id) pairs for a run; the id is None for the old single-agent layout."""
    args = manifest.get("args") or {}
    if "conditions" in args:
        return [(c, c["id"]) for c in args["conditions"]] or [(None, None)]
    return [(args.get("agent"), None)]


def score_run(run: Path, truth_source: str = "recorded") -> list[dict[str, Any]]:
    manifest = _json(run / "manifest.json")
    if not isinstance(manifest, dict) or not isinstance(manifest.get("incidents"), list):
        raise ValueError(f"invalid or missing manifest: {run}")
    rows = []
    for spec in manifest["incidents"]:
        name = f"{spec['index']:03d}-{spec['fault_id']}"
        if Path(name).name != name:
            raise ValueError(f"unsafe incident name: {name!r}")
        d = run / "incidents" / name
        result = _json(d / "result.json") or {}
        for config, cid in _units(run, manifest):
            if cid is None:
                agent_dir, agent = d / "agent", result.get("agent")
            else:
                agent_dir, agent = d / "conditions" / cid, (result.get("conditions") or {}).get(cid)
            row = score_incident(d, spec, config, agent_dir, agent, truth_source)
            rows.append({"run": str(run), **row})
    return rows


def score_runs(run_dirs: list[Path], truth_source: str = "recorded") -> dict[str, Any]:
    """Versioned scorecard: per-row scores plus one metrics group per distinct condition config."""
    resolved = [Path(r).resolve() for r in run_dirs]
    if not resolved or len(resolved) != len(set(resolved)):
        raise ValueError("need one or more distinct run directories")
    rows = [row for run in resolved for row in score_run(run, truth_source)]
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        config = row["config"]
        # Without a named model, identical configs from different runs may not be the same model.
        key = (
            {"config": config}
            if isinstance(config, dict) and config.get("model")
            else {"config": config, "run": row["run"]}
        )
        groups.setdefault(json.dumps(key, sort_keys=True), []).append(row)
    return {
        "version": VERSION,
        "truth_source": truth_source,
        "incidents": rows,
        "groups": [
            {
                "condition": g[0]["condition"],
                "config": g[0]["config"],
                "runs": sorted({r["run"] for r in g}),
                "metrics": aggregate(g),
            }
            for _, g in sorted(groups.items())
        ],
    }


def _pct(r: dict[str, Any]) -> str:
    if not r["denominator"]:
        return "-"
    ci = f" [{r['wilson_95'][0]:.0%}, {r['wilson_95'][1]:.0%}]" if r["wilson_95"] else ""
    return f"{r['numerator']}/{r['denominator']}{ci}"


def markdown(card: dict[str, Any]) -> str:
    """Human summary: detection per fault, then agent metrics per condition."""
    by_fault: dict[str, list[dict[str, Any]]] = {}
    seen = set()
    for r in card["incidents"]:
        if (r["run"], r["incident"]) not in seen:  # one physical incident, many conditions
            seen.add((r["run"], r["incident"]))
            by_fault.setdefault(r["fault_id"], []).append(r)
    lines = ["| fault | n | detected/valid | latency p50 s | statuses |", "|---|---|---|---|---|"]
    for fid, rs in sorted(by_fault.items()):
        valid = [r for r in rs if r["status"] in {"detected", "undetected"}]
        lat = _distribution([r["detection_latency_s"] for r in rs])["p50"]
        statuses = ", ".join(
            f"{s}={sum(r['status'] == s for r in rs)}" for s in sorted({r["status"] for r in rs})
        )
        lat_s = f"{lat:.0f}" if lat is not None else "-"
        lines.append(
            f"| {fid} | {len(rs)} | {sum(r['status'] == 'detected' for r in valid)}/{len(valid)} "
            f"| {lat_s} | {statuses} |"
        )
    groups = [g for g in card["groups"] if g["config"]]
    if groups:
        lines += [
            "",
            "| condition | attempts | RCA strict | remediation | harmful | outcomes | Brier | cost USD |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for g in groups:
            m = g["metrics"]
            outcomes = ", ".join(f"{k}={v}" for k, v in m["agent_status_counts"].items())
            brier = f"{m['brier']['value']:.3f}" if m["brier"]["value"] is not None else "-"
            cost = f"{m['cost']['measured_usd']:.4f}" if m["cost"]["measured_usd"] is not None else "unknown"
            lines.append(
                f"| {g['condition']} | {m['attempts']} | {_pct(m['rca_strict'])} "
                f"| {_pct(m['remediation_correct'])} | {_pct(m['harmful_action'])} "
                f"| {outcomes} | {brier} | {cost} |"
            )
    return "\n".join(lines) + "\n"

#!/usr/bin/env python3
"""Ingest aggregate metrics from a finished pagerbench campaign scorecard."""

from __future__ import annotations

import argparse
import json
import math
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = ROOT / "site/data/evaluation.json"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


def read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read valid JSON from {path}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return value


def safe_archive_url(value: str) -> str:
    parsed = urlsplit(value)
    if parsed.scheme == "https" and parsed.netloc:
        return value
    if not parsed.scheme and not parsed.netloc and value and not value.startswith("//"):
        return value
    raise ValueError("archive URL must be HTTPS or a relative site path")


def physical_key(row: dict) -> tuple:
    return (row.get("index"), row.get("fault_id"), row.get("seed"))


def row_key(row: dict) -> tuple:
    return (*physical_key(row), row.get("config", {}).get("id"))


def nearest_rank(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, math.ceil(percentile * len(ordered)) - 1)
    return round(ordered[index], 3)


def load_ledger(path: Path) -> dict:
    if not path.is_file():
        raise ValueError(f"Missing request ledger: {path}")
    try:
        connection = sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True)
        try:
            rows = connection.execute(
                "SELECT state, COUNT(*), SUM(charge), SUM(bound) FROM requests GROUP BY state"
            ).fetchall()
        finally:
            connection.close()
    except sqlite3.Error as exc:
        raise ValueError(f"Cannot read request ledger: {path}") from exc

    states = {
        state: {"count": count, "chargeUsd": charge or 0.0, "boundUsd": bound or 0.0}
        for state, count, charge, bound in rows
    }
    measured = states.get("measured", {"count": 0, "chargeUsd": 0.0})
    unknown = states.get("unknown", {"count": 0, "chargeUsd": 0.0})
    bound_exceeded = states.get("bound_exceeded", {"count": 0, "chargeUsd": 0.0, "boundUsd": 0.0})
    pending_states = {"reserved", "pending"}
    reserved = sum(v["count"] for k, v in states.items() if k in pending_states)
    reserved_usd = sum(v["chargeUsd"] for k, v in states.items() if k in pending_states)
    return {
        "measuredRequests": measured["count"],
        "unknownRequests": unknown["count"],
        "parsedMeasuredUsd": format(measured["chargeUsd"], ".12g"),
        "unknownReservationUsd": format(unknown["chargeUsd"], ".12g"),
        "reservedRequests": reserved,
        "reservedUsd": format(reserved_usd, ".12g"),
        "boundExceededRequests": bound_exceeded["count"],
        "boundExceededChargeUsd": format(bound_exceeded["chargeUsd"], ".12g"),
        "boundExceededBoundUsd": format(bound_exceeded["boundUsd"], ".12g"),
        "priceBoundExceeded": bound_exceeded["count"] > 0,
        "ledgerStates": {
            state: {
                "requests": value["count"],
                "chargeUsd": format(value["chargeUsd"], ".12g"),
                "boundUsd": format(value["boundUsd"], ".12g"),
            }
            for state, value in sorted(states.items())
        },
        "completeTotal": False,
    }


def metric_k_n(metrics: dict, key: str, rows: list[dict], field: str) -> dict:
    metric = metrics.get(key) if isinstance(metrics, dict) else None
    if (
        isinstance(metric, dict)
        and isinstance(metric.get("numerator"), int)
        and isinstance(metric.get("denominator"), int)
    ):
        return {"k": metric["numerator"], "n": metric["denominator"]}
    scored = [row.get(field) for row in rows if row.get(field) is not None]
    return {"k": sum(value is True for value in scored), "n": len(scored)}


def build_cohort(run_root: Path, cohort_id: str, label: str, archive_url: str) -> dict:
    if not ID_RE.fullmatch(cohort_id):
        raise ValueError("cohort id must be a lowercase URL-safe slug")
    if not label.strip() or len(label) > 120:
        raise ValueError("label must contain 1 to 120 characters")
    archive_url = safe_archive_url(archive_url)
    if not run_root.is_dir():
        raise ValueError(f"Campaign root is not a directory: {run_root}")

    scorecard_path = run_root / "scorecard.json"
    manifest_path = run_root / "manifest.json"
    campaign_path = run_root / "campaign.json"
    if not scorecard_path.is_file():
        raise ValueError(f"Missing scorecard: {scorecard_path}")
    if not manifest_path.is_file() or not campaign_path.is_file():
        raise ValueError("Campaign requires manifest.json and campaign.json")
    scorecard = read_json(scorecard_path)
    manifest = read_json(manifest_path)
    campaign = read_json(campaign_path)
    if not isinstance(manifest.get("git_sha"), str) or not re.fullmatch(
        r"[0-9a-fA-F]{7,64}", manifest["git_sha"]
    ):
        raise ValueError("Manifest is missing a valid source SHA")
    if not isinstance(manifest.get("git_dirty"), bool) or not isinstance(manifest.get("started_at"), str):
        raise ValueError("Manifest is missing dirty-state or start-time provenance")
    incidents = scorecard.get("incidents")
    groups = scorecard.get("groups")
    if not isinstance(incidents, list) or not incidents or not isinstance(groups, list) or not groups:
        raise ValueError("Scorecard must contain incident rows and condition groups")
    planned_physical = manifest.get("incidents")
    if not isinstance(planned_physical, list) or not planned_physical:
        raise ValueError("Manifest has no planned physical attempts")
    manifest_keys = [physical_key(item) for item in planned_physical]
    if any(
        not isinstance(item.get("index"), int)
        or not isinstance(item.get("fault_id"), str)
        or not isinstance(item.get("seed"), int)
        for item in planned_physical
    ):
        raise ValueError("Manifest physical attempt keys have invalid types")
    if any(None in key for key in manifest_keys) or len(set(manifest_keys)) != len(manifest_keys):
        raise ValueError("Manifest physical attempt keys are missing or duplicated")
    conditions_from_campaign = campaign.get("conditions")
    if not isinstance(conditions_from_campaign, list) or not conditions_from_campaign:
        conditions_from_campaign = [group.get("config", {}) for group in groups]
    condition_ids = [config.get("id") for config in conditions_from_campaign]
    if any(not isinstance(value, str) or not value for value in condition_ids):
        raise ValueError("Campaign conditions must have IDs")
    if len(set(condition_ids)) != len(condition_ids):
        raise ValueError("Campaign contains duplicate condition IDs")
    expected_pairs = {(*key, condition_id) for key in manifest_keys for condition_id in condition_ids}
    actual_pairs = [row_key(row) for row in incidents]
    if len(set(actual_pairs)) != len(actual_pairs):
        raise ValueError("Scorecard contains duplicate condition/physical-attempt rows")
    if set(actual_pairs) - expected_pairs:
        raise ValueError("Scorecard contains rows outside manifest and campaign coverage")
    coverage_missing = expected_pairs - set(actual_pairs)

    # Unify rows by configured condition. Preserve scorecard aggregates when available.
    by_condition: dict[str, list[dict]] = defaultdict(list)
    for row in incidents:
        condition_id = row.get("config", {}).get("id")
        if not isinstance(condition_id, str) or not condition_id:
            raise ValueError("Every scorecard incident must identify its condition")
        by_condition[condition_id].append(row)
    group_by_id = {
        group.get("config", {}).get("id"): group
        for group in groups
        if isinstance(group, dict) and isinstance(group.get("config"), dict)
    }
    condition_configs = conditions_from_campaign

    conditions = []
    for config in condition_configs:
        condition_id = config.get("id")
        rows = by_condition.get(condition_id, [])
        group = group_by_id.get(condition_id, {})
        metrics = group.get("metrics", {})
        statuses = Counter(str(row.get("agent_status") or "not_started") for row in rows)
        valid = sum(row.get("schema_and_citations_valid") is True for row in rows)
        invalid_submissions = sum(row.get("agent_status") == "failed" for row in rows)
        parsed_costs = [row.get("parsed_response_cost_usd") for row in rows]
        parsed_costs = [cost for cost in parsed_costs if isinstance(cost, (int, float))]
        strategy = str(config.get("strategy", ""))
        if strategy == "tool_agent" and config.get("runbooks") is False:
            strategy_label = "without runbooks"
        else:
            strategy_label = {
                "tool_agent": "tool agent",
                "single_prompt": "single prompt",
            }.get(strategy, strategy.replace("_", " "))
        conditions.append(
            {
                "id": condition_id,
                "label": f"{config.get('model', condition_id)} · {strategy_label}".strip(" ·"),
                "status": (next(iter(statuses)) if len(statuses) == 1 else "mixed")
                if statuses
                else "missing_record",
                "statusCounts": dict(sorted(statuses.items())),
                "reportValid": {"k": valid, "n": len(rows)},
                "invalidSubmissions": invalid_submissions,
                "strictRca": metric_k_n(metrics, "rca_strict", rows, "rca_strict"),
                "remediationCorrect": metric_k_n(metrics, "remediation_correct", rows, "remediation_correct"),
                "parsedCostUsd": format(sum(parsed_costs), ".12g") if parsed_costs else None,
                "billingUncertain": any(row.get("billing_uncertain") is True for row in rows)
                or any(row.get("cost_state") in {"partial", "unknown"} for row in rows),
            }
        )
    if set(by_condition) - set(condition_ids):
        raise ValueError("Scorecard contains a condition absent from campaign configuration")

    # Physical status and detection use one row per physical incident, not six observer rows.
    physical: dict[tuple, list[dict]] = defaultdict(list)
    for row in incidents:
        physical[physical_key(row)].append(row)
    physical_statuses: Counter[str] = Counter()
    detection_latency = []
    for rows in physical.values():
        statuses = {str(row.get("status") or "unknown") for row in rows}
        status = next(iter(statuses)) if len(statuses) == 1 else "mixed"
        physical_statuses[status] += 1
        if status == "detected":
            latencies = [row.get("detection_latency_s") for row in rows]
            latencies = [value for value in latencies if isinstance(value, (int, float))]
            if latencies:
                detection_latency.append(float(latencies[0]))

    planned_attempts = len(planned_physical)
    expected_conditions = len(condition_ids)
    planned_condition_rows = planned_attempts * expected_conditions
    invocation_count = sum(row.get("invocation_observed") is True for row in incidents)
    detected = physical_statuses.get("detected", 0)

    status_counts = Counter(str(row.get("agent_status") or "not_started") for row in incidents)
    report_valid = sum(row.get("schema_and_citations_valid") is True for row in incidents)
    invalid_submissions = sum(row.get("agent_status") == "failed" for row in incidents)
    deadline_count = status_counts.get("deadline_exceeded", 0)
    fault_names = sorted({str(item.get("fault_id")) for item in planned_physical if item.get("fault_id")})
    injection_markers: Counter[str] = Counter()
    physical_result_statuses: Counter[str] = Counter()
    terminal_physical_statuses = {"detected", "undetected", "invalid", "error"}
    for planned in planned_physical:
        result_path = (
            run_root
            / "physics"
            / "incidents"
            / f"{planned['index']:03d}-{planned['fault_id']}"
            / "result.json"
        )
        if not result_path.is_file():
            injection_markers["unknown"] += 1
            physical_result_statuses["unknown"] += 1
            continue
        try:
            result = read_json(result_path)
        except ValueError:
            injection_markers["unknown"] += 1
            physical_result_statuses["unknown"] += 1
            continue
        result_status = result.get("status")
        if result_status in terminal_physical_statuses:
            physical_result_statuses[result_status] += 1
        else:
            physical_result_statuses["unknown"] += 1
        marker = result.get("injected_at", "__missing__")
        if isinstance(marker, (int, float)) and not isinstance(marker, bool):
            injection_markers["injected"] += 1
        elif marker is None:
            injection_markers["not_injected"] += 1
        else:
            injection_markers["unknown"] += 1
    actual_injected = injection_markers.get("injected", 0)
    completed_physical = sum(
        count for status, count in physical_result_statuses.items() if status in terminal_physical_statuses
    )
    detection_summary = {
        "detectedPhysicalAttempts": detected,
        "plannedPhysicalAttempts": planned_attempts,
        "actualInjectedPhysicalIncidents": actual_injected,
        "physicalInjectionMarkerCounts": dict(sorted(injection_markers.items())),
        "physicalResultStatusCounts": dict(sorted(physical_result_statuses.items())),
        "latencySeconds": {
            "n": len(detection_latency),
            "median": round(median(detection_latency), 3) if detection_latency else None,
            "p90": nearest_rank(detection_latency, 0.90),
        },
    }
    ledger = load_ledger(run_root / "budget.sqlite")
    physical_rows = len(physical)
    if physical_rows > planned_attempts:
        raise ValueError("Scorecard has more physical attempts than the manifest plan")
    abort_reason = scorecard.get("abort_reason")
    injection_markers_complete = not injection_markers.get("unknown", 0)
    if abort_reason:
        run_status = "aborted"
    elif (
        not coverage_missing
        and physical_rows == planned_attempts
        and not physical_statuses.get("unrun", 0)
        and injection_markers_complete
    ):
        run_status = "complete"
    else:
        run_status = "incomplete"
    return {
        "id": cohort_id,
        "label": label.strip(),
        "status": run_status,
        "archiveUrl": archive_url,
        "startedAt": manifest.get("started_at"),
        "source": {"gitSha": manifest.get("git_sha"), "dirty": manifest.get("git_dirty")},
        "plannedPhysicalIncidents": planned_attempts,
        "physicalIncidents": actual_injected,
        "completedPhysicalAttempts": completed_physical,
        "physicalStatusCounts": dict(sorted(physical_statuses.items())),
        "physicalInjectionMarkerCounts": dict(sorted(injection_markers.items())),
        "physicalResultStatusCounts": dict(sorted(physical_result_statuses.items())),
        "physicalInjectionUnknown": injection_markers.get("unknown", 0),
        "physicalNotInjected": injection_markers.get("not_injected", 0),
        "scorecardCoverageComplete": not coverage_missing,
        "missingConditionAttemptRows": len(coverage_missing),
        "conditionRecords": len(incidents),
        "plannedConditionRecords": planned_condition_rows,
        "observedInvocations": invocation_count,
        "conditionsPerIncident": expected_conditions,
        "conditionHeading": (
            f"{physical_rows} physical attempt records · {expected_conditions} paired conditions"
        ),
        "conditionDescription": (
            "Per-condition K/N scores and report coverage. The conditions share "
            "physical cases; do not pool them as independent incidents."
        ),
        "physicalLabel": (
            f"{completed_physical} completed attempts; {actual_injected} recorded injected; "
            f"{injection_markers.get('not_injected', 0)} explicitly not injected; "
            f"{injection_markers.get('unknown', 0)} missing injection records "
            f"({physical_statuses.get('unrun', 0)} planned unrun)"
        ),
        "fault": f"{len(fault_names)} planned fault types" if len(fault_names) != 1 else fault_names[0],
        "faultCount": len(fault_names),
        "detectionSummary": detection_summary,
        "statusSummary": dict(sorted(status_counts.items())),
        "reportSummary": {
            "valid": report_valid,
            "invalid": invalid_submissions,
            "deadlineExceeded": deadline_count,
            "denominator": len(incidents),
        },
        # Avoid a pooled cohort score across the six different investigation conditions.
        "strictRca": None,
        "remediation": None,
        "requestLedger": ledger,
        "abortReason": abort_reason,
        "conditions": conditions,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign_root", type=Path)
    parser.add_argument("--id", required=True, dest="cohort_id")
    parser.add_argument("--label", required=True)
    parser.add_argument("--archive-url", required=True)
    parser.add_argument(
        "--data",
        type=Path,
        default=DEFAULT_DATA,
        help="UI JSON asset to update (default: site/data/evaluation.json)",
    )
    args = parser.parse_args()
    try:
        cohort = build_cohort(args.campaign_root.resolve(), args.cohort_id, args.label, args.archive_url)
        data = read_json(args.data)
        if not isinstance(data.get("cohorts"), list):
            raise ValueError("UI data asset must contain a cohorts array")
        data["cohorts"] = [item for item in data["cohorts"] if item.get("id") != cohort["id"]]
        data["cohorts"].append(cohort)
        if cohort["status"] == "complete" and cohort["plannedPhysicalIncidents"] >= 100:
            data["formalEvaluation"] = {
                "status": "results_available",
                "plannedPhysicalIncidents": cohort["plannedPhysicalIncidents"],
                "conditionsPerIncident": cohort["conditionsPerIncident"],
                "plannedConditionRecords": cohort["plannedConditionRecords"],
                "physicalIncidentsCompleted": cohort["physicalIncidents"],
                "conditionRecordsCompleted": cohort["conditionRecords"],
                "cohorts": [cohort["id"]],
                "note": "Derived from the finished campaign scorecard.",
            }
        tmp = args.data.with_suffix(args.data.suffix + ".tmp")
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        tmp.replace(args.data)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(
        f"Updated {args.data}: {cohort['id']} "
        f"({cohort['physicalIncidents']}/{cohort['plannedPhysicalIncidents']} "
        "injected physical attempts)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Compare explicitly selected scorecard conditions, paired by fault ID and seed.

Intervals are exploratory cluster bootstrap percentiles. A fault ID is used as
one cluster (not an inferred biological or deployment family); all its seeds are
resampled together. Matching IDs and seeds alone does not prove equivalent
physical runs, configuration, or independent fault clusters.
"""

from __future__ import annotations

import argparse
import json
import math
import random
from collections import Counter
from pathlib import Path
from typing import Any

BOOTSTRAP_SEED = 12345
BOOTSTRAP_SAMPLES = 10000


def _selected(card: dict[str, Any], condition: str) -> dict[tuple[str, int], dict[str, Any]]:
    if card.get("version") != 1 or not isinstance(card.get("incidents"), list):
        raise ValueError("expected a version 1 scorecard with incidents")
    rows: dict[tuple[str, int], dict[str, Any]] = {}
    for row in card["incidents"]:
        if not isinstance(row, dict) or not isinstance(row.get("config"), dict):
            continue
        if row["config"].get("id") != condition:
            continue
        fault, seed = row.get("fault_id"), row.get("seed")
        if not isinstance(fault, str) or not fault or not isinstance(seed, int) or isinstance(seed, bool):
            raise ValueError(f"condition {condition!r} contains an incident with missing fault or seed")
        key = fault, seed
        if key in rows:
            raise ValueError(f"duplicate fault/seed in condition {condition!r}: {key}")
        rows[key] = row
    if not rows:
        raise ValueError(f"condition not found or has no incidents: {condition!r}")
    configs = {json.dumps(row["config"], sort_keys=True) for row in rows.values()}
    if len(configs) != 1:
        raise ValueError(f"condition {condition!r} has inconsistent configurations")
    return rows


def _key(key: tuple[str, int]) -> dict[str, Any]:
    return {"fault_id": key[0], "seed": key[1]}


def _outcome(row: dict[str, Any], field: str) -> bool | None:
    outcome = row.get(field)
    if isinstance(outcome, bool):
        return outcome
    # An explicitly expected agent's terminal failure is a miss, provided its
    # ground truth exists; absence of truth or an unknown state stays unknown.
    if (
        row.get("agent_expected") is True
        and row.get("ground_truth_available") is True
        and row.get("agent_status")
        in {
            "crashed",
            "failed",
            "budget_exhausted",
            "deadline_exceeded",
            "cancelled",
            "not_started",
            "unavailable",
        }
    ):
        return False
    return None


def _metric(
    pairs: list[tuple[tuple[str, int], dict[str, Any], dict[str, Any]]], field: str
) -> dict[str, Any]:
    observed: list[tuple[str, bool, bool]] = []
    unknown: list[dict[str, Any]] = []
    for key, old, new in pairs:
        a, b = _outcome(old, field), _outcome(new, field)
        if a is None or b is None:
            unknown.append({**_key(key), "old": a, "new": b})
        else:
            observed.append((key[0], a, b))
    n = len(observed)
    old_correct = sum(a for _, a, _ in observed)
    new_correct = sum(b for _, _, b in observed)
    difference = (new_correct - old_correct) / n if n else None
    clusters: dict[str, list[tuple[bool, bool]]] = {}
    for fault, a, b in observed:
        clusters.setdefault(fault, []).append((a, b))
    interval = None
    if len(clusters) >= 2:
        rng = random.Random(BOOTSTRAP_SEED)
        ids = sorted(clusters)
        estimates = []
        for _ in range(BOOTSTRAP_SAMPLES):
            sample = [pair for _ in ids for pair in clusters[rng.choice(ids)]]
            estimates.append(sum(int(b) - int(a) for a, b in sample) / len(sample))
        estimates.sort()
        interval = [
            estimates[math.ceil(0.025 * len(estimates)) - 1],
            estimates[math.ceil(0.975 * len(estimates)) - 1],
        ]
    return {
        "denominator": n,
        "old_correct": old_correct,
        "new_correct": new_correct,
        "old_only_correct": sum(a and not b for _, a, b in observed),
        "new_only_correct": sum(b and not a for _, a, b in observed),
        "difference_new_minus_old": difference,
        "unknown_pairs": unknown,
        "fault_clusters": len(clusters),
        "exploratory_bootstrap_95": interval,
    }


def compare(
    old_card: dict[str, Any], new_card: dict[str, Any], old_condition: str, new_condition: str
) -> dict[str, Any]:
    old = _selected(old_card, old_condition)
    new = _selected(new_card, new_condition)
    matched = sorted(old.keys() & new.keys())
    physical_excluded: list[dict[str, Any]] = []
    detection_excluded: list[dict[str, Any]] = []
    eligible = []
    for key in matched:
        a, b = old[key], new[key]
        statuses = (a.get("status"), b.get("status"))
        entry = {**_key(key), "old_status": statuses[0], "new_status": statuses[1]}
        if any(status not in {"detected", "undetected"} for status in statuses):
            physical_excluded.append(entry)
        elif statuses != ("detected", "detected"):
            detection_excluded.append(entry)
        else:
            eligible.append((key, a, b))
    return {
        "version": 1,
        "old_condition": old_condition,
        "new_condition": new_condition,
        "old_config": next(iter(old.values()))["config"],
        "new_config": next(iter(new.values()))["config"],
        "coverage": {
            "old_incidents": len(old),
            "new_incidents": len(new),
            "matched": len(matched),
            "only_old": [_key(k) for k in sorted(old.keys() - new.keys())],
            "only_new": [_key(k) for k in sorted(new.keys() - old.keys())],
            "old_status_counts": dict(sorted(Counter(str(r.get("status")) for r in old.values()).items())),
            "new_status_counts": dict(sorted(Counter(str(r.get("status")) for r in new.values()).items())),
            "old_agent_status_counts": dict(
                sorted(Counter(str(r.get("agent_status")) for r in old.values()).items())
            ),
            "new_agent_status_counts": dict(
                sorted(Counter(str(r.get("agent_status")) for r in new.values()).items())
            ),
            "physical_excluded": physical_excluded,
            "detection_excluded": detection_excluded,
            "common_detected_pairs": len(eligible),
            "common_detected_keys": [_key(key) for key, _, _ in eligible],
        },
        "strict_rca": _metric(eligible, "rca_strict"),
        "remediation": _metric(eligible, "remediation_correct"),
        "method": {
            "bootstrap": "percentile; resample fault IDs with replacement, retaining all paired seeds",
            "seed": BOOTSTRAP_SEED,
            "replicates": BOOTSTRAP_SAMPLES,
            "interval_minimum_clusters": 2,
            "limitations": "Exploratory intervals assume independent fault clusters. Matching fault and "
            "seed does not establish physical or configuration equivalence.",
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old_scorecard", type=Path)
    parser.add_argument("new_scorecard", type=Path)
    parser.add_argument("--old-condition", required=True)
    parser.add_argument("--new-condition", required=True)
    parser.add_argument("--out", type=Path, help="new output path; existing files are never overwritten")
    args = parser.parse_args()
    result = compare(
        json.loads(args.old_scorecard.read_text()),
        json.loads(args.new_scorecard.read_text()),
        args.old_condition,
        args.new_condition,
    )
    result["old_scorecard"] = str(args.old_scorecard.resolve())
    result["new_scorecard"] = str(args.new_scorecard.resolve())
    content = json.dumps(result, indent=2, allow_nan=False) + "\n"
    if args.out is None:
        print(content, end="")
    else:
        with args.out.open("x") as output:
            output.write(content)


if __name__ == "__main__":
    main()

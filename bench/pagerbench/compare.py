"""Paired comparison of two conditions, matched by (fault id, seed).

Only incidents both conditions saw detected are compared. A terminal agent
failure counts as a miss. The interval is an exploratory cluster bootstrap that
resamples fault ids (all seeds of a fault together); matching fault and seed
does not prove the two physical incidents behaved identically.
"""

from __future__ import annotations

import math
import random
from collections import Counter
from typing import Any

BOOTSTRAP_SEED = 12345
BOOTSTRAP_SAMPLES = 10_000
METRICS = ("rca_strict", "remediation_correct")
Key = tuple[str, int]


def _select(card: dict[str, Any], condition: str) -> dict[Key, dict[str, Any]]:
    rows: dict[Key, dict[str, Any]] = {}
    for row in card.get("incidents", []):
        if row.get("condition") != condition and (row.get("config") or {}).get("id") != condition:
            continue
        key = (row["fault_id"], row["seed"])
        if key in rows:
            raise ValueError(f"duplicate fault/seed in condition {condition!r}: {key}")
        rows[key] = row
    if not rows:
        raise ValueError(f"condition not found or has no incidents: {condition!r}")
    return rows


def conditions(card: dict[str, Any]) -> list[str]:
    return sorted({r["condition"] for r in card.get("incidents", []) if r.get("condition")})


def _outcome(row: dict[str, Any], field: str) -> bool | None:
    value = row.get(field)
    if isinstance(value, bool):
        return value
    if row.get("ground_truth_available") and row.get("agent_status") not in (None, "complete"):
        return False  # crashed, failed, budget_exhausted, deadline_exceeded, unrun: a miss
    return None


def _bootstrap(observed: list[tuple[str, bool, bool]]) -> list[float] | None:
    clusters: dict[str, list[tuple[bool, bool]]] = {}
    for fault, a, b in observed:
        clusters.setdefault(fault, []).append((a, b))
    if len(clusters) < 2:
        return None
    rng, ids = random.Random(BOOTSTRAP_SEED), sorted(clusters)
    estimates = []
    for _ in range(BOOTSTRAP_SAMPLES):
        sample = [pair for _ in ids for pair in clusters[rng.choice(ids)]]
        estimates.append(sum(int(b) - int(a) for a, b in sample) / len(sample))
    estimates.sort()
    return [estimates[math.ceil(q * len(estimates)) - 1] for q in (0.025, 0.975)]


def _metric(pairs: list[tuple[Key, dict[str, Any], dict[str, Any]]], field: str) -> dict[str, Any]:
    observed, unknown = [], []
    for key, a_row, b_row in pairs:
        a, b = _outcome(a_row, field), _outcome(b_row, field)
        if a is None or b is None:
            unknown.append({"fault_id": key[0], "seed": key[1], "a": a, "b": b})
        else:
            observed.append((key[0], a, b))
    n = len(observed)
    a_k, b_k = sum(a for _, a, _ in observed), sum(b for _, _, b in observed)
    return {
        "denominator": n,
        "a_correct": a_k,
        "b_correct": b_k,
        "a_only_correct": sum(a and not b for _, a, b in observed),
        "b_only_correct": sum(b and not a for _, a, b in observed),
        "difference_b_minus_a": (b_k - a_k) / n if n else None,
        "fault_clusters": len({f for f, _, _ in observed}),
        "exploratory_bootstrap_95": _bootstrap(observed),
        "unknown_pairs": unknown,
    }


def compare(card_a: dict[str, Any], card_b: dict[str, Any], cond_a: str, cond_b: str) -> dict[str, Any]:
    a, b = _select(card_a, cond_a), _select(card_b, cond_b)
    matched = sorted(a.keys() & b.keys())
    excluded, pairs = [], []
    for key in matched:
        statuses = (a[key]["status"], b[key]["status"])
        if statuses == ("detected", "detected"):
            pairs.append((key, a[key], b[key]))
        else:
            excluded.append(
                {"fault_id": key[0], "seed": key[1], "a_status": statuses[0], "b_status": statuses[1]}
            )
    return {
        "a": cond_a,
        "b": cond_b,
        "coverage": {
            "matched": len(matched),
            "only_a": [list(k) for k in sorted(a.keys() - b.keys())],
            "only_b": [list(k) for k in sorted(b.keys() - a.keys())],
            "not_both_detected": excluded,
            "paired": len(pairs),
            "a_agent_status": dict(Counter(str(r["agent_status"]) for r in a.values())),
            "b_agent_status": dict(Counter(str(r["agent_status"]) for r in b.values())),
        },
        **{field: _metric(pairs, field) for field in METRICS},
        "method": {
            "bootstrap": "percentile over fault-id clusters",
            "seed": BOOTSTRAP_SEED,
            "replicates": BOOTSTRAP_SAMPLES,
        },
    }

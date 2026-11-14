"""Prepare a reproducible 20-fault MiMo reference cohort from existing specs."""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
from collections import Counter
from dataclasses import asdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from pagerbench import campaign, noise, runner, stack

LOADS = ("low", "medium", "high")
LOAD_TARGET = (7, 7, 6)
NOISE_TARGET = (6, 9, 5)
SELECTION_VERSION = "one-per-fault-balanced-v1"
REFERENCE_CONDITIONS = [
    {
        "id": f"mimo-{label}",
        "backend": "openrouter",
        "model": "xiaomi/mimo-v2.6-flash",
        "providers": "darkbloom,xiaomi,deepinfra",
        "strategy": "single_prompt" if label == "single_prompt" else "tool_agent",
        "runbooks": label != "no_runbooks",
        "effort": "medium",
        "max_completion_tokens": 4096,
    }
    for label in ("tool_agent", "single_prompt", "no_runbooks")
]


def select_specs(manifest: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Select by plan fields only, using exhaustive DP and deterministic index ties."""
    ids = manifest["args"]["faults"]
    if len(ids) != 20 or len(set(ids)) != 20:
        raise ValueError("expected 20 unique portable fault IDs")
    candidates = [
        s for s in manifest["incidents"] if isinstance(s.get("index"), int) and 0 <= s["index"] < 77
    ]
    if len(candidates) != 77 or len({s["index"] for s in candidates}) != 77:
        raise ValueError("expected original planned indices 0 through 76")
    choices: dict[str, list[dict[str, Any]]] = {fid: [] for fid in ids}
    for s in candidates:
        if s["fault_id"] not in choices or s["load"]["name"] not in LOADS or len(s["noise"]) > 2:
            raise ValueError("unexpected source specification")
        choices[s["fault_id"]].append(s)
    # State is low/medium/high load counts and zero/one/two noise counts.
    states: dict[tuple[int, ...], tuple[int, ...]] = {(0, 0, 0, 0, 0, 0): ()}
    for fid in ids:
        if not choices[fid]:
            raise ValueError(f"fault has no original injected candidate: {fid}")
        next_states: dict[tuple[int, ...], tuple[int, ...]] = {}
        for counts, indexes in states.items():
            for s in choices[fid]:
                updated = list(counts)
                updated[LOADS.index(s["load"]["name"])] += 1
                updated[3 + len(s["noise"])] += 1
                key = tuple(updated)
                candidate = (*indexes, s["index"])
                if key not in next_states or candidate < next_states[key]:
                    next_states[key] = candidate
        states = next_states
    target = (*LOAD_TARGET, *NOISE_TARGET)
    best_counts, best_indices = min(
        states.items(),
        key=lambda item: (sum((a - b) ** 2 for a, b in zip(item[0], target, strict=True)), item[1]),
    )
    selected = {s["index"]: s for s in candidates}
    result = [selected[index] for index in sorted(best_indices)]
    return result, {
        "target_load_counts": dict(zip(LOADS, LOAD_TARGET, strict=True)),
        "actual_load_counts": dict(zip(LOADS, best_counts[:3], strict=True)),
        "target_noise_counts": dict(zip(("0", "1", "2"), NOISE_TARGET, strict=True)),
        "actual_noise_counts": dict(zip(("0", "1", "2"), best_counts[3:], strict=True)),
        "selected_faults": dict(Counter(s["fault_id"] for s in result)),
    }


def prepare(source: Path, destination: Path) -> dict[str, Any]:
    raw = {name: (source / f"{name}.json").read_bytes() for name in ("manifest", "campaign", "scorecard")}
    manifest = json.loads(raw["manifest"])
    specs, balance = select_specs(manifest)
    selection = {
        "version": SELECTION_VERSION,
        "criterion": "First 77 planned injected indices only; select one per fault minimizing squared "
        "deviation from load 7/7/6 and noise 6/9/5; ties lexicographic by index in "
        "manifest fault order. Uses no model outputs, scores, detection or truth.",
        "source_root": str(source.resolve()),
        **{f"source_{name}_sha256": hashlib.sha256(data).hexdigest() for name, data in raw.items()},
        "selected_indices": [s["index"] for s in specs],
        "selected_specs": specs,
        "balance": balance,
        "reference_model": "xiaomi/mimo-v2.6-flash",
        "conditions": REFERENCE_CONDITIONS,
        "budget_usd": 1.5,
        "liquid_reserved_usd": 0.25,
        "limitations": "Historical GLM and reference outcomes are matched by spec and seed, "
        "not the same live fault.",
    }
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("x") as f:
        json.dump(selection, f, indent=2)
        f.write("\n")
    return selection


def execute(source: Path, selection_path: Path, price_path: Path, out: Path) -> dict[str, Any]:
    """Validate frozen provenance and launch only through the budgeted campaign core."""
    if out.exists():
        raise ValueError("output already exists")
    raw = {name: (source / f"{name}.json").read_bytes() for name in ("manifest", "campaign", "scorecard")}
    selection_bytes = selection_path.read_bytes()
    selection = json.loads(selection_bytes)
    manifest = json.loads(raw["manifest"])
    for name, data in raw.items():
        if hashlib.sha256(data).hexdigest() != selection.get(f"source_{name}_sha256"):
            raise ValueError(f"source {name} hash differs from selection")
    chosen, balance = select_specs(manifest)
    if (
        selection.get("version") != SELECTION_VERSION
        or selection.get("selected_specs") != chosen
        or selection.get("selected_indices") != [s["index"] for s in chosen]
        or selection.get("balance") != balance
        or selection.get("conditions") != REFERENCE_CONDITIONS
        or selection.get("budget_usd") != 1.5
        or selection.get("liquid_reserved_usd") != 0.25
    ):
        raise ValueError("selection differs from the approved deterministic plan")
    prices_bytes = price_path.read_bytes()
    if len(prices_bytes) > 2_000_000:
        raise ValueError("price snapshot exceeds size limit")
    prices = json.loads(prices_bytes)
    endpoints = prices["models"]["xiaomi/mimo-v2.6-flash"]["response"]["data"]["endpoints"]
    maxima = {
        "prompt": Decimal("0.00000014"),
        "completion": Decimal("0.00000028"),
        "input_cache_read": Decimal("0.0000000028"),
    }
    try:
        for provider in ("darkbloom", "xiaomi", "deepinfra"):
            matches = [e for e in endpoints if str(e.get("provider_name", "")).lower() == provider]
            if not matches:
                raise ValueError(f"approved provider missing from price snapshot: {provider}")
            for endpoint in matches:
                for key, maximum in maxima.items():
                    value = Decimal(str(endpoint["pricing"][key]))
                    if not value.is_finite() or value < 0 or value > maximum:
                        raise ValueError(f"provider price exceeds approved bound: {provider} {key}")
    except (InvalidOperation, KeyError) as exc:
        raise ValueError("invalid provider price snapshot") from exc
    if Decimal(65536) * maxima["prompt"] + Decimal(4096) * maxima["completion"] > Decimal("0.011"):
        raise ValueError("request cost assumption is insufficient")
    specs = []
    for spec in chosen:
        path = source / "physics" / "incidents" / f"{spec['index']:03d}-{spec['fault_id']}"
        result = json.loads((path / "result.json").read_text())
        if result.get("injected_at") is None or json.loads((path / "spec.json").read_text()) != spec:
            raise ValueError("selected incident was not injected or specification changed")
        restored = runner.IncidentSpec(
            **{
                **spec,
                "load": stack.LoadProfile(**spec["load"]),
                "noise": tuple(noise.Noise(**n) for n in spec["noise"]),
            }
        )
        if json.loads(json.dumps(asdict(restored))) != spec:
            raise ValueError("specification cannot be round-tripped")
        specs.append(restored)
    card = json.loads(raw["scorecard"])
    for spec in chosen:
        for suffix in ("tool_agent", "single_prompt", "no_runbooks"):
            rows = [
                row
                for row in card["incidents"]
                if row.get("index") == spec["index"]
                and (row.get("config") or {}).get("id") == f"glm-{suffix}"
            ]
            if (
                len(rows) != 1
                or rows[0].get("fault_id") != spec["fault_id"]
                or rows[0].get("seed") != spec["seed"]
            ):
                raise ValueError("historical GLM comparison row missing or ambiguous")
    conditions = [
        {
            **c,
            "max_request_cost_usd": 0.011,
            "max_cost_usd": 0.33,
            "max_request_bytes": 65536,
            "http_attempts_per_call": 1,
        }
        for c in REFERENCE_CONDITIONS
    ]
    # The reference comparison declares no prompt, tool, registry or baseline-policy
    # changes. Preserve the immutable selection and fail closed on any drift.
    if selection.get("allowed_changed_hashes", []) != []:
        raise ValueError("this reference selection does not permit comparison hash changes")
    current = campaign._condition_configs(30, 120, 2, conditions)
    old_conditions = json.loads(raw["campaign"]).get("conditions", [])
    hash_keys = (
        "prompt_sha256",
        "tool_schema_sha256",
        "evidence_tool_registry_sha256",
        "baseline_source_sha256",
    )
    comparison_hashes = {}
    for condition in current:
        legacy_id = condition["id"].replace("mimo-", "glm-", 1)
        legacy = [item for item in old_conditions if item.get("id") == legacy_id]
        if len(legacy) != 1:
            raise ValueError(f"historical condition missing or ambiguous: {legacy_id}")
        for key in hash_keys:
            if not isinstance(condition.get(key), str) or legacy[0].get(key) != condition[key]:
                raise ValueError(f"undeclared comparison hash drift: {legacy_id} {key}")
        comparison_hashes[legacy_id] = {key: condition[key] for key in hash_keys}
    if "conditions_override" not in inspect.signature(campaign.run_campaign).parameters:
        raise RuntimeError("budgeted MiMo campaign profile is unavailable; cannot execute")
    files = {
        "source_manifest.json": raw["manifest"],
        "source_campaign.json": raw["campaign"],
        "source_scorecard.json": raw["scorecard"],
        "selection.json": selection_bytes,
        "provider_prices.json": prices_bytes,
    }
    metadata: dict[str, Any] = {
        f"source_{name}_sha256": hashlib.sha256(data).hexdigest() for name, data in raw.items()
    }
    metadata.update(
        selection_sha256=hashlib.sha256(selection_bytes).hexdigest(),
        provider_prices_sha256=hashlib.sha256(prices_bytes).hexdigest(),
        source_root=str(source.resolve()),
        comparison_hashes=comparison_hashes,
        selection=selection,
        limitations="Historical GLM and MiMo are noncontemporaneous matched physical attempts.",
    )
    return campaign.run_campaign(
        manifest["args"]["faults"],
        reps=manifest["args"]["reps"],
        seed=manifest["args"]["seed"],
        out_dir=out,
        budget_usd=1.5,
        max_llm_calls=30,
        deadline_s=120,
        hold_s=manifest["args"]["hold_s"],
        detect_timeout_s=manifest["args"]["detect_timeout_s"],
        parallel_conditions=2,
        planned_specs=specs,
        selection_metadata=metadata,
        selection_files=files,
        conditions_override=conditions,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--selection", type=Path, required=True)
    parser.add_argument("--execute", action="store_true", help="run live faults and paid MiMo requests")
    parser.add_argument("--price-snapshot", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if not args.execute:
        if args.price_snapshot or args.out:
            parser.error("--price-snapshot and --out require --execute")
        result = prepare(args.source, args.selection)
        print(
            json.dumps(
                {"selected_indices": result["selected_indices"], "balance": result["balance"]}, indent=2
            )
        )
    else:
        if not args.price_snapshot or not args.out:
            parser.error("--execute requires --price-snapshot and --out")
        result = execute(args.source, args.selection, args.price_snapshot, args.out)
        if result.get("abort_reason"):
            raise SystemExit(130 if result["abort_reason"] == "cancelled" else 1)


if __name__ == "__main__":
    main()

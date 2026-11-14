"""Run a predeclared subset of completed campaign specifications as a new cohort."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
from dataclasses import asdict
from pathlib import Path
from typing import Any

from pagerbench import campaign, noise, runner, stack


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_plan(
    source: Path, selection_path: Path
) -> tuple[list[runner.IncidentSpec], dict[str, Any], dict[str, Any], dict[str, bytes]]:
    """Validate a locked selection without reading or exposing truth to agents."""
    selection_bytes = selection_path.read_bytes()
    manifest_bytes = (source / "manifest.json").read_bytes()
    campaign_bytes = (source / "campaign.json").read_bytes()
    scorecard_bytes = (source / "scorecard.json").read_bytes()
    selection = json.loads(selection_bytes)
    manifest = json.loads(manifest_bytes)
    source_campaign = json.loads(campaign_bytes)
    card = json.loads(scorecard_bytes)
    if (
        not isinstance(selection, dict)
        or not isinstance(selection.get("criterion"), str)
        or not selection["criterion"].strip()
        or not isinstance(selection.get("intervention"), str)
        or not selection["intervention"].strip()
    ):
        raise ValueError("selection requires nonempty criterion and intervention")
    budget = selection.get("campaign_budget_usd")
    if (
        isinstance(budget, bool)
        or not isinstance(budget, (int, float))
        or not math.isfinite(budget)
        or budget <= 0
    ):
        raise ValueError("selection requires a finite positive campaign_budget_usd")
    for key, data in (
        ("source_manifest_sha256", manifest_bytes),
        ("source_campaign_sha256", campaign_bytes),
        ("source_scorecard_sha256", scorecard_bytes),
    ):
        if selection.get(key) != _hash(data):
            raise ValueError(f"{key} does not match source")
    if card.get("abort_reason") is not None:
        raise ValueError("source campaign did not finish normally")
    args = source_campaign["args"]
    if manifest["args"] != args or args.get("parallel_conditions") != 2:
        raise ValueError("source manifest/config mismatch or unsupported source concurrency")
    if args.get("worker_watchdog_grace_s") != campaign.WORKER_WATCHDOG_GRACE_S:
        raise ValueError("watchdog grace differs from source")
    old_conditions = source_campaign["conditions"]
    current_conditions = campaign._condition_configs(args["max_llm_calls"], args["deadline_s"], 2)
    if len(old_conditions) != 6 or [c["id"] for c in old_conditions] != [c["id"] for c in current_conditions]:
        raise ValueError("source must contain six expected conditions in original order")
    hash_keys = {
        "prompt_sha256",
        "tool_schema_sha256",
        "evidence_tool_registry_sha256",
        "baseline_source_sha256",
    }
    allowed = selection.get("allowed_changed_hashes", [])
    expected = selection.get("expected_current_hashes", {})
    if (
        not isinstance(allowed, list)
        or any(not isinstance(k, str) or k not in hash_keys for k in allowed)
        or len(set(allowed)) != len(allowed)
        or not isinstance(expected, dict)
    ):
        raise ValueError("invalid allowed_changed_hashes or expected_current_hashes")
    if set(expected) != ({c["id"] for c in current_conditions} if allowed else set()):
        raise ValueError("expected_current_hashes must cover each condition when hash changes are allowed")
    for old, current in zip(old_conditions, current_conditions, strict=True):
        if any(old.get(k) != v for k, v in current.items() if k not in hash_keys):
            raise ValueError("source model/provider/strategy configuration differs")
        declared = expected.get(current["id"], {})
        if not isinstance(declared, dict) or set(declared) != set(allowed):
            raise ValueError("expected_current_hashes must specify every allowed hash per condition")
        for key in hash_keys:
            if key in allowed:
                if declared[key] != current[key]:
                    raise ValueError("expected_current_hashes do not match current implementation")
            elif old.get(key) != current.get(key):
                raise ValueError(f"undeclared source hash drift: {key}")
        if (
            old.get("observer_concurrency") != 2
            or old.get("max_request_bytes") != 65536
            or old.get("http_attempts_per_call") != 1
        ):
            raise ValueError("source request controls differ")
        if any(old.get(k) != args[k] for k in ("max_llm_calls", "deadline_s")):
            raise ValueError("source condition budgets differ")
    source_specs = manifest["incidents"]
    rows = card.get("incidents")
    expected_rows = {
        (s["index"], s["fault_id"], s["seed"], c["id"]) for s in source_specs for c in old_conditions
    }
    if not isinstance(rows, list) or len(rows) != len(expected_rows):
        raise ValueError("source scorecard must contain all planned condition records")
    actual_rows = {
        (row.get("index"), row.get("fault_id"), row.get("seed"), (row.get("config") or {}).get("id"))
        for row in rows
    }
    if actual_rows != expected_rows or any(row.get("status") == "unrun" for row in rows):
        raise ValueError("source scorecard keys or status do not match source plan")
    if len(source_specs) != 100 or len({s["index"] for s in source_specs}) != len(source_specs):
        raise ValueError("source must contain 100 uniquely indexed planned attempts")
    by_index = {s["index"]: s for s in source_specs}
    selected = selection.get("selected_indices")
    if (
        not isinstance(selected, list)
        or not selected
        or any(type(x) is not int for x in selected)
        or len(set(selected)) != len(selected)
        or any(x not in by_index for x in selected)
    ):
        raise ValueError("selected_indices must contain distinct known integer indices")
    specs = []
    for index in selected:
        s = by_index[index]
        spec = runner.IncidentSpec(
            **{
                **s,
                "load": stack.LoadProfile(**s["load"]),
                "noise": tuple(noise.Noise(**n) for n in s["noise"]),
            }
        )
        if json.loads(json.dumps(asdict(spec))) != s:
            raise ValueError(f"spec round-trip differs for index {index}")
        result_path = source / "physics" / "incidents" / f"{index:03d}-{spec.fault_id}" / "result.json"
        if not result_path.exists():
            raise ValueError(f"source result missing for index {index}")
        if json.loads((result_path.parent / "spec.json").read_text()) != s:
            raise ValueError(f"physical specification differs from manifest for index {index}")
        result = json.loads(result_path.read_text())
        source_order = (result.get("agent") or {}).get("condition_order")
        if result.get("status") == "detected" and source_order is None:
            raise ValueError(f"detected source result lacks condition order for index {index}")
        if source_order is not None:
            ordered = [c["id"] for c in current_conditions]
            random.Random(args["seed"]).shuffle(ordered)
            shift = index % len(ordered)
            if source_order != ordered[shift:] + ordered[:shift]:
                raise ValueError(f"source condition order mismatch for index {index}")
        specs.append(spec)
    if len({(s.fault_id, s.seed) for s in specs}) != len(specs):
        raise ValueError("duplicate comparison pair keys")
    metadata = {
        "source_root": str(source.resolve()),
        "source_manifest_sha256": _hash(manifest_bytes),
        "source_campaign_sha256": _hash(campaign_bytes),
        "source_scorecard_sha256": _hash(scorecard_bytes),
        "selection_sha256": _hash(selection_bytes),
        "selection": selection,
        "limitations": "Targeted subset selected after baseline analysis; comparison is exploratory. "
        "Matched planned specs do not imply identical live observations.",
    }
    files = {
        "source_manifest.json": manifest_bytes,
        "source_campaign.json": campaign_bytes,
        "source_scorecard.json": scorecard_bytes,
        "selection.json": selection_bytes,
    }
    return specs, args, metadata, files


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--selection", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("output already exists")
    specs, config, metadata, files = load_plan(args.source, args.selection)
    campaign.run_campaign(
        config["faults"],
        reps=config["reps"],
        seed=config["seed"],
        out_dir=args.out,
        budget_usd=metadata["selection"]["campaign_budget_usd"],
        max_llm_calls=config["max_llm_calls"],
        deadline_s=config["deadline_s"],
        hold_s=config["hold_s"],
        detect_timeout_s=config["detect_timeout_s"],
        parallel_conditions=2,
        planned_specs=specs,
        selection_metadata=metadata,
        selection_files=files,
    )


if __name__ == "__main__":
    main()

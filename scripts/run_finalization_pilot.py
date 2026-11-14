"""Prepare or run the predeclared two-case finalization-reserve pilot."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sqlite3
import subprocess
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path
from typing import Any

from pagerbench import campaign, noise, runner, stack

INDICES = (0, 4)
BUDGET_USD = 0.15
ROOT = Path(__file__).resolve().parents[1]
IMPLEMENTATION_FILES = (
    "agent/pageragent/graph.py",
    "bench/pagerbench/campaign.py",
    "agent/pageragent/openrouter.py",
    "agent/pageragent/__main__.py",
    "bench/pagerbench/__main__.py",
    "agent/pageragent/llm.py",
    "scripts/run_finalization_pilot.py",
)
HASHES = ("prompt_sha256", "tool_schema_sha256", "evidence_tool_registry_sha256", "baseline_source_sha256")
PROFILE = {
    "backend": "openrouter",
    "model": "xiaomi/mimo-v2.6-flash",
    "providers": "darkbloom,xiaomi,deepinfra",
    "strategy": "tool_agent",
    "runbooks": True,
    "effort": "medium",
    "max_completion_tokens": 4096,
    "max_request_cost_usd": 0.011,
    "max_cost_usd": 0.33,
    "max_request_bytes": 65536,
    "http_attempts_per_call": 1,
}


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def candidate_identity() -> dict[str, Any]:
    """Bind a clean candidate implementation before and after plan creation."""

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(ROOT), *args], check=True, text=True, capture_output=True
        ).stdout.strip()

    head = git("rev-parse", "HEAD")
    if git("status", "--porcelain"):
        raise ValueError("candidate checkout must be clean before preparing or executing")
    return {
        "git_head": head,
        "git_dirty": False,
        "files_sha256": {name: digest((ROOT / name).read_bytes()) for name in IMPLEMENTATION_FILES},
    }


def inputs(source: Path) -> dict[str, bytes]:
    return {
        "source_manifest.json": (source / "manifest.json").read_bytes(),
        "source_campaign.json": (source / "campaign.json").read_bytes(),
        "source_scorecard.json": (source / "scorecard.json").read_bytes(),
        "provider_prices.json": (source / "provenance" / "provider_prices.json").read_bytes(),
        "reference_selection.json": (source / "provenance" / "selection.json").read_bytes(),
    }


def validate_source(raw: dict[str, bytes]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    manifest = json.loads(raw["source_manifest.json"])
    config = json.loads(raw["source_campaign.json"])
    scorecard = json.loads(raw["source_scorecard.json"])
    ref = json.loads(raw["reference_selection.json"])
    if scorecard.get("abort_reason") is not None:
        raise ValueError("source MiMo cohort did not finish normally")
    source_specs = manifest.get("incidents", [])
    if len(source_specs) != 20 or source_specs != ref.get("selected_specs"):
        raise ValueError("source manifest differs from frozen 20-case selection")
    rows = scorecard.get("incidents", [])
    expected = {
        (s["index"], s["fault_id"], s["seed"], f"mimo-{strategy}")
        for s in source_specs
        for strategy in ("tool_agent", "single_prompt", "no_runbooks")
    }
    actual = {
        (r.get("index"), r.get("fault_id"), r.get("seed"), (r.get("config") or {}).get("id")) for r in rows
    }
    if len(rows) != 60 or actual != expected or any(row.get("status") == "unrun" for row in rows):
        raise ValueError("source scorecard must contain 60 finished or failed records")
    selected = [s for s in source_specs if s["index"] in INDICES]
    if [s["index"] for s in selected] != list(INDICES):
        raise ValueError("source lacks the two declared original indices")
    if [s["fault_id"] for s in selected] != ["queue-poison-message", "notifications-timeout-config"]:
        raise ValueError("declared pilot indices do not match expected faults")
    if config.get("args") != manifest.get("args"):
        raise ValueError("source campaign and manifest arguments differ")
    provenance = config["args"].get("matched_selection") or {}
    if provenance.get("selection_sha256") != digest(raw["reference_selection.json"]) or provenance.get(
        "provider_prices_sha256"
    ) != digest(raw["provider_prices.json"]):
        raise ValueError("source provenance hashes differ")
    old = [c for c in config["conditions"] if c.get("id") == "mimo-tool_agent"]
    if len(old) != 1:
        raise ValueError("source tool-agent condition missing or ambiguous")
    for key, value in PROFILE.items():
        if old[0].get(key) != value:
            raise ValueError(f"source condition control differs: {key}")
    if old[0].get("provider_fallbacks") is not True:
        raise ValueError("source provider fallback control differs")
    if old[0].get("reserve_final_seconds", 0) != 0:
        raise ValueError("source investigation did not use the zero-reserve policy")
    for key, value in (("max_llm_calls", 30), ("deadline_s", 120), ("observer_concurrency", 2)):
        if old[0].get(key) != value:
            raise ValueError(f"source condition setting differs: {key}")
    new = campaign._condition_configs(30, 120, 2, conditions())
    if any(c.get("provider_fallbacks") is not True for c in new):
        raise ValueError("candidate provider fallback control differs")
    if any(any(c.get(k) != old[0].get(k) for k in HASHES) for c in new):
        raise ValueError("source/current prompt, tool, registry or baseline hash differs")
    prices = json.loads(raw["provider_prices.json"])
    endpoints = prices["models"][PROFILE["model"]]["response"]["data"]["endpoints"]
    for provider in ("darkbloom", "xiaomi", "deepinfra"):
        matches = [e for e in endpoints if str(e.get("provider_name", "")).lower() == provider]
        if not matches:
            raise ValueError(f"provider absent from price snapshot: {provider}")
        for endpoint in matches:
            for key, maximum in (
                ("prompt", "0.00000014"),
                ("completion", "0.00000028"),
                ("input_cache_read", "0.0000000028"),
            ):
                price = Decimal(str(endpoint["pricing"][key]))
                if not price.is_finite() or price < 0 or price > Decimal(maximum):
                    raise ValueError(f"provider price exceeds bound: {provider} {key}")
    return manifest, selected


def conditions() -> list[dict[str, Any]]:
    return [
        {**PROFILE, "id": f"mimo-reserve-{reserve}", "reserve_final_seconds": reserve} for reserve in (0, 60)
    ]


def budget_evidence(source: Path, prior_ledgers: list[Path], liquid_batch: Path) -> dict[str, Any]:
    """Snapshot completed prior ledgers and enforce the combined $2 ceiling."""
    if len(prior_ledgers) < 3 or len({p.resolve() for p in prior_ledgers}) != len(prior_ledgers):
        raise ValueError("provide distinct prior ledgers: reference, all M5 attempts, MiMo compatibility")
    if prior_ledgers[0].resolve() != (source / "budget.sqlite").resolve():
        raise ValueError("first prior ledger must be the source reference budget")
    ledgers: list[dict[str, Any]] = []
    for path in prior_ledgers:
        if not path.is_file():
            raise ValueError(f"prior ledger is missing: {path}")
        wal = Path(str(path) + "-wal")
        if wal.exists() and wal.stat().st_size:
            raise ValueError(f"prior ledger has an uncheckpointed WAL: {path}")
        raw_bytes = path.read_bytes()
        with sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True) as db:
            rows = db.execute(
                "SELECT id, bound, charge, state, provider FROM requests ORDER BY id"
            ).fetchall()
            if not rows or any(row[3] not in {"measured", "unknown"} for row in rows):
                raise ValueError(f"prior ledger empty or contains pending/invalid reservations: {path}")
            if db.execute("SELECT reason FROM campaign_stop WHERE id=1").fetchone():
                raise ValueError(f"prior ledger has an active campaign stop: {path}")
            if any(
                isinstance(bound, bool)
                or not isinstance(bound, (int, float))
                or not math.isfinite(bound)
                or bound <= 0
                or (state == "unknown" and (not isinstance(charge, (int, float)) or charge < bound))
                for _, bound, charge, state, _ in rows
            ):
                raise ValueError("invalid prior bound or insufficient unknown reservation")
            if any(
                isinstance(charge, bool)
                or not isinstance(charge, (int, float))
                or not math.isfinite(charge)
                or charge < 0
                for _, _, charge, _, _ in rows
            ):
                raise ValueError("invalid prior request charge")
        parent_files = {
            name: digest((path.parent / name).read_bytes())
            for name in ("manifest.json", "result.json", "demo.json")
            if (path.parent / name).is_file()
        }
        if path == prior_ledgers[-1] and (path.parent / "result.json").is_file():
            compat_result = json.loads((path.parent / "result.json").read_text())
            if (compat_result.get("response") or {}).get("model") != PROFILE["model"]:
                raise ValueError("MiMo compatibility result has a different model")
        ledgers.append(
            {
                "path": str(path.resolve()),
                "sha256": digest(raw_bytes),
                "parent_artifact_hashes": parent_files,
                "requests": [
                    dict(zip(("id", "bound", "charge", "state", "provider"), row, strict=True))
                    for row in rows
                ],
                "charged_or_reserved_usd": sum(float(row[2]) for row in rows),
            }
        )
    manifest_bytes = (liquid_batch / "manifest.json").read_bytes()
    settings_bytes = (liquid_batch / "selection.json").read_bytes()
    manifest, settings = json.loads(manifest_bytes), json.loads(settings_bytes)
    reviews = manifest["reviews"]
    if (
        not isinstance(reviews, list)
        or len(reviews) != len(settings["paths"])
        or any(
            row.get("state") not in {"complete", "failed", "missing_report", "invalid_source"}
            for row in reviews
        )
    ):
        raise ValueError("Liquid batch is not complete")
    reference_manifest = json.loads((source / "manifest.json").read_text())
    expected_paths = [
        str(
            (
                source
                / "conditions"
                / "mimo-tool_agent"
                / "incidents"
                / f"{s['index']:03d}-{s['fault_id']}"
                / "agent"
            ).resolve()
        )
        for s in reference_manifest["incidents"]
    ]
    if (
        len(expected_paths) != 20
        or settings["paths"] != expected_paths
        or [row.get("source") for row in reviews] != expected_paths
        or [row.get("index") for row in reviews] != list(range(20))
    ):
        raise ValueError("Liquid batch does not cover the selected MiMo source paths in order")
    liquid_db = liquid_batch / "batch.sqlite"
    if not liquid_db.is_file() or (
        Path(str(liquid_db) + "-wal").exists() and Path(str(liquid_db) + "-wal").stat().st_size
    ):
        raise ValueError("Liquid batch ledger missing or has an uncheckpointed WAL")
    with sqlite3.connect(f"file:{liquid_db.resolve()}?mode=ro", uri=True) as db:
        db_rows = [
            dict(zip(("index", "source", "state", "reserved_usd", "cost_usd", "error"), row, strict=True))
            for row in db.execute("SELECT idx,source,state,reserved,cost,error FROM reviews ORDER BY idx")
        ]
    if db_rows != reviews:
        raise ValueError("Liquid batch ledger and manifest differ")
    for row in reviews:
        reserve, cost = row.get("reserved_usd"), row.get("cost_usd")
        if (
            isinstance(reserve, bool)
            or not isinstance(reserve, (int, float))
            or not math.isfinite(reserve)
            or reserve < 0
            or (
                cost is not None
                and (
                    isinstance(cost, bool)
                    or not isinstance(cost, (int, float))
                    or not math.isfinite(cost)
                    or cost < 0
                )
            )
            or (cost is None and row["state"] in {"complete", "failed"} and reserve <= 0)
        ):
            raise ValueError("invalid Liquid review charge or reservation")
    prior = settings["prior_charges"]
    if prior != manifest.get("prior_charges"):
        raise ValueError("Liquid prior charges differ from batch settings")
    amounts = [
        *prior,
        *(row["reserved_usd"] if row.get("cost_usd") is None else row["cost_usd"] for row in reviews),
    ]
    if any(
        isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or x < 0
        for x in amounts
    ):
        raise ValueError("invalid Liquid charge")
    liquid_total = sum(float(x) for x in amounts)
    if not math.isclose(liquid_total, float(manifest["charged_or_reserved_usd"]), rel_tol=0, abs_tol=1e-9):
        raise ValueError("Liquid batch total does not match its entries and prior charges")
    prior_total = sum(x["charged_or_reserved_usd"] for x in ledgers) + liquid_total
    if prior_total + BUDGET_USD > 2 + 1e-9:
        raise ValueError("prior charges plus pilot cap exceed the $2 total")
    return {
        "prior_ledgers": ledgers,
        "liquid_batch_root": str(liquid_batch.resolve()),
        "liquid_batch_sqlite_sha256": digest(liquid_db.read_bytes()),
        "liquid_manifest_sha256": digest(manifest_bytes),
        "liquid_settings_sha256": digest(settings_bytes),
        "liquid_manifest": manifest,
        "liquid_settings": settings,
        "liquid_charged_or_reserved_usd": liquid_total,
        "prior_total_usd": prior_total,
        "pilot_cap_usd": BUDGET_USD,
        "overall_cap_usd": 2.0,
    }


def prepare(
    source: Path, selection_path: Path, prior_ledgers: list[Path], liquid_batch: Path
) -> dict[str, Any]:
    raw = inputs(source)
    _, specs = validate_source(raw)
    plan = {
        "criterion": "Predeclared two-case targeted follow-up: original indices 0 and 4, selected after "
        "early deadline observations, not a blind accuracy sample.",
        "indices": list(INDICES),
        "specs": specs,
        "campaign_budget_usd": BUDGET_USD,
        "conditions": conditions(),
        "source_root": str(source.resolve()),
        **{name.replace(".json", "_sha256"): digest(data) for name, data in raw.items()},
    }
    plan["candidate_implementation"] = candidate_identity()
    plan["reference_selection"] = json.loads(raw["reference_selection.json"])
    plan["budget_evidence"] = budget_evidence(source, prior_ledgers, liquid_batch)
    selection_path.parent.mkdir(parents=True, exist_ok=True)
    with selection_path.open("x") as f:
        json.dump(plan, f, indent=2)
        f.write("\n")
    return plan


def execute(
    source: Path, selection_path: Path, out: Path, prior_ledgers: list[Path], liquid_batch: Path
) -> dict[str, Any]:
    if out.exists():
        raise ValueError("output exists")
    selection_bytes = selection_path.read_bytes()
    plan = json.loads(selection_bytes)
    raw = inputs(source)
    manifest, selected = validate_source(raw)
    if plan.get("candidate_implementation") != candidate_identity():
        raise ValueError("candidate implementation changed after preparation")
    if plan.get("budget_evidence") != budget_evidence(source, prior_ledgers, liquid_batch):
        raise ValueError("prior budget evidence changed after the prospective plan")
    for name, data in raw.items():
        if plan.get(name.replace(".json", "_sha256")) != digest(data):
            raise ValueError(f"source bytes changed: {name}")
    if (
        plan.get("indices") != list(INDICES)
        or plan.get("specs") != selected
        or plan.get("conditions") != conditions()
        or plan.get("campaign_budget_usd") != BUDGET_USD
    ):
        raise ValueError("pilot plan differs from predeclared protocol")
    specs = []
    for s in selected:
        path = source / "physics" / "incidents" / f"{s['index']:03d}-{s['fault_id']}"
        if json.loads((path / "spec.json").read_text()) != s or not (path / "result.json").exists():
            raise ValueError("source physical result/specification missing or changed")
        spec = runner.IncidentSpec(
            **{
                **s,
                "load": stack.LoadProfile(**s["load"]),
                "noise": tuple(noise.Noise(**n) for n in s["noise"]),
            }
        )
        if json.loads(json.dumps(asdict(spec))) != s:
            raise ValueError("source specification cannot be restored")
        specs.append(spec)
    files = {
        key: raw[key]
        for key in (
            "source_manifest.json",
            "source_campaign.json",
            "source_scorecard.json",
            "provider_prices.json",
        )
    }
    files["selection.json"] = selection_bytes
    metadata = {name.replace(".json", "_sha256"): digest(data) for name, data in files.items()}
    metadata.update(
        source_root=str(source.resolve()),
        selection=plan,
        limitations="Targeted pilot chosen after reference deadline observations; not a blind benchmark.",
    )
    args = manifest["args"]
    return campaign.run_campaign(
        args["faults"],
        reps=args["reps"],
        seed=args["seed"],
        out_dir=out,
        budget_usd=BUDGET_USD,
        max_llm_calls=30,
        deadline_s=120,
        hold_s=args["hold_s"],
        detect_timeout_s=args["detect_timeout_s"],
        parallel_conditions=2,
        planned_specs=specs,
        selection_metadata=metadata,
        selection_files=files,
        conditions_override=conditions(),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--selection", type=Path, required=True)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--prepare", action="store_true")
    action.add_argument("--execute", action="store_true", help="run live faults and paid model requests")
    parser.add_argument("--out", type=Path)
    parser.add_argument(
        "--prior-ledger",
        action="append",
        type=Path,
        required=True,
        help="completed ledgers in order: MiMo reference, every M5 attempt, MiMo compatibility",
    )
    parser.add_argument("--liquid-batch", type=Path, required=True)
    args = parser.parse_args()
    if args.prepare:
        if args.out:
            parser.error("--out is only accepted with --execute")
        plan = prepare(args.source, args.selection, args.prior_ledger, args.liquid_batch)
        print(
            json.dumps(
                {
                    "indices": plan["indices"],
                    "selection": str(args.selection),
                    "prior_total_usd": plan["budget_evidence"]["prior_total_usd"],
                    "pilot_cap_usd": BUDGET_USD,
                },
                indent=2,
            )
        )
    else:
        if not args.out:
            parser.error("--execute requires --out")
        result = execute(args.source, args.selection, args.out, args.prior_ledger, args.liquid_batch)
        if result.get("abort_reason"):
            raise SystemExit(130 if result["abort_reason"] == "cancelled" else 1)


if __name__ == "__main__":
    main()

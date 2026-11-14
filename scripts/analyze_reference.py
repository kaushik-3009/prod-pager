"""Compare saved historical GLM and new MiMo records without model or lab calls."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import Counter
from pathlib import Path
from typing import Any

from pagerbench import scoring

STRATEGIES = ("tool_agent", "single_prompt", "no_runbooks")


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load(path: Path) -> Any:
    return json.loads(path.read_text())


def _rows(
    card: dict[str, Any], prefix: str, selected: dict[int, dict[str, Any]]
) -> dict[tuple[int, str], dict[str, Any]]:
    found: dict[tuple[int, str], dict[str, Any]] = {}
    for row in card["incidents"]:
        index = row.get("index")
        if index not in selected:
            continue
        spec = selected[index]
        if row.get("fault_id") != spec["fault_id"] or row.get("seed") != spec["seed"]:
            raise ValueError(f"fault/seed mismatch at index {index}")
        condition = (row.get("config") or {}).get("id")
        for strategy in STRATEGIES:
            if condition == f"{prefix}-{strategy}":
                key = (index, strategy)
                if key in found:
                    raise ValueError(f"duplicate condition row {key}")
                found[key] = row
    expected = {(index, strategy) for index in selected for strategy in STRATEGIES}
    if set(found) != expected:
        raise ValueError(f"missing or unexpected selected {prefix} rows: {len(expected - set(found))}")
    return found


def _summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    observed = [r for r in rows if r.get("invocation_observed")]
    costs = [r["parsed_response_cost_usd"] for r in observed if r.get("parsed_response_cost_usd") is not None]
    return {
        "planned": len(rows),
        "physical_status": dict(Counter(str(r.get("status")) for r in rows)),
        "agent_status": dict(Counter(str(r.get("agent_status") or "not_recorded") for r in rows)),
        "observed_invocations": len(observed),
        "schema_and_citations_valid": sum(r.get("schema_and_citations_valid") is True for r in observed),
        "schema_validity": {
            "true": sum(r.get("schema_valid") is True for r in observed),
            "false": sum(r.get("schema_valid") is False for r in observed),
            "unknown": sum(r.get("schema_valid") is None for r in observed),
        },
        "citation_validity": {
            "true": sum(r.get("citations_valid") is True for r in observed),
            "false": sum(r.get("citations_valid") is False for r in observed),
            "unknown": sum(r.get("citations_valid") is None for r in observed),
        },
        "valid_report_field_service_primary": {
            "true": sum(r.get("field_service_primary") is True for r in observed),
            "false": sum(r.get("field_service_primary") is False for r in observed),
            "unknown": sum(r.get("field_service_primary") is None for r in observed),
        },
        "valid_report_field_mechanism": {
            "true": sum(r.get("field_mechanism") is True for r in observed),
            "false": sum(r.get("field_mechanism") is False for r in observed),
            "unknown": sum(r.get("field_mechanism") is None for r in observed),
        },
        "strict_rca": {
            "true": sum(r.get("rca_strict") is True for r in rows),
            "false": sum(r.get("rca_strict") is False for r in rows),
            "unknown": sum(r.get("rca_strict") is None for r in rows),
        },
        "remediation": {
            "true": sum(r.get("remediation_correct") is True for r in rows),
            "false": sum(r.get("remediation_correct") is False for r in rows),
            "unknown": sum(r.get("remediation_correct") is None for r in rows),
        },
        "parsed_cost": {
            "measured_response_sum_usd": sum(costs) if costs else None,
            "observed_invocations_with_cost": len(costs),
            "observed_invocations": len(observed),
            "billing_uncertain_invocations": sum(bool(r.get("billing_uncertain")) for r in observed),
        },
    }


def _transcript_activity(
    root: Path, prefix: str, strategy: str, rows: list[dict[str, Any]]
) -> dict[str, Any]:
    """Summarize recorded events; absent or partially written transcripts remain unknown."""
    models: Counter[str] = Counter()
    providers: Counter[str] = Counter()
    latencies: list[float] = []
    tool_latencies: list[float] = []
    costs: list[float] = []
    responses = intents = no_response = ambiguous = unreadable = 0
    tool_results = matched = observed_transcripts = unfinished_transcripts = 0

    def finite(value: Any) -> float | None:
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
            return float(value)
        return None

    for row in rows:
        if not row.get("invocation_observed"):
            continue
        path = (
            root
            / "conditions"
            / f"{prefix}-{strategy}"
            / "incidents"
            / row["incident"]
            / "agent"
            / "transcript.jsonl"
        )
        try:
            events = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
            if not all(isinstance(event, dict) for event in events):
                raise ValueError("non-object transcript event")
        except (OSError, ValueError):
            unreadable += 1
            continue
        observed_transcripts += 1
        if not any(event.get("kind") == "finish" for event in events):
            unfinished_transcripts += 1
        attempts = [e for e in events if e.get("kind") == "request_attempt"]
        llms = [e for e in events if e.get("kind") == "llm" and not e.get("replayed")]
        tools = [e for e in events if e.get("kind") == "tool"]
        intents += len(attempts)
        responses += len(llms)
        tool_results += len(tools)
        for event in llms:
            response = event.get("response") if isinstance(event.get("response"), dict) else {}
            models[str(event.get("model") or response.get("model") or "unknown")] += 1
            providers[str(response.get("provider") or "unknown")] += 1
            usage = event.get("usage") if isinstance(event.get("usage"), dict) else {}
            cost = finite(usage.get("cost_usd"))
            if cost is not None and cost >= 0:
                costs.append(cost)
        for event in tools:
            elapsed = finite(event.get("latency_s"))
            if elapsed is not None and elapsed >= 0:
                tool_latencies.append(elapsed)
        for event in attempts:
            step = event.get("step")
            if not isinstance(step, int) or isinstance(step, bool):
                ambiguous += 1
                continue
            matching_attempts = [a for a in attempts if a.get("step") == step]
            matching_responses = [r for r in llms if r.get("step") == step]
            if len(matching_attempts) != 1 or len(matching_responses) > 1:
                ambiguous += 1
            elif not matching_responses:
                no_response += 1
            else:
                start, end = finite(event.get("ts")), finite(matching_responses[0].get("ts"))
                if start is None or end is None or end < start:
                    ambiguous += 1
                else:
                    matched += 1
                    latencies.append(end - start)
    return {
        "observed_invocations": sum(bool(r.get("invocation_observed")) for r in rows),
        "readable_transcripts": observed_transcripts,
        "missing_or_unreadable_transcripts": unreadable,
        "transcripts_without_finish_event": unfinished_transcripts,
        "parsed_nonreplayed_responses": responses,
        "actual_model_counts": dict(models),
        "actual_provider_counts": dict(providers),
        "reported_response_cost": {
            "n": len(costs),
            "response_denominator": responses,
            "sum_usd": sum(costs) if costs else None,
        },
        "request_intents_recorded": intents,
        "intents_without_nonreplayed_response": no_response,
        "ambiguous_intents": ambiguous,
        "matched_response_elapsed_s": {
            **scoring._distribution(latencies),
            "matched": matched,
            "meaning": "intent to parsed response including local overhead",
        },
        "recorded_tool_latency_s": {**scoring._distribution(tool_latencies), "tool_results": tool_results},
        "limitations": "Intents may fail before network; unmatched intents do not establish charges. "
        "Missing responses are censored, never zero latency; ledger remains the cost authority.",
    }


def analyze(
    old_root: Path, new_root: Path, selection_path: Path, decision_batch: Path | None = None
) -> dict[str, Any]:
    selection = _load(selection_path)
    old_manifest = old_root / "manifest.json"
    old_score = old_root / "scorecard.json"
    if (
        _digest(old_root / "campaign.json") != selection["source_campaign_sha256"]
        or _digest(old_manifest) != selection["source_manifest_sha256"]
        or _digest(old_score) != selection["source_scorecard_sha256"]
    ):
        raise ValueError("selection source hashes do not match historical artifacts")
    provenance = new_root / "provenance"
    for filename, expected_hash in (
        ("selection.json", _digest(selection_path)),
        ("source_manifest.json", selection["source_manifest_sha256"]),
        ("source_campaign.json", selection["source_campaign_sha256"]),
        ("source_scorecard.json", selection["source_scorecard_sha256"]),
    ):
        if _digest(provenance / filename) != expected_hash:
            raise ValueError(f"reference provenance differs: {filename}")
    selected = {s["index"]: s for s in selection["selected_specs"]}
    if len(selected) != 20 or sorted(selected) != selection["selected_indices"]:
        raise ValueError("selection must contain exactly 20 distinct selected specs")
    new_manifest = _load(new_root / "manifest.json")
    if new_manifest["incidents"] != selection["selected_specs"]:
        raise ValueError("reference manifest specs differ from selected source specs")
    old = _rows(_load(old_score), "glm", selected)
    new_card_path = new_root / "scorecard.json"
    if new_card_path.exists():
        new_card = _load(new_card_path)
        scoring_source = "persisted reference scorecard"
    else:
        new_card = scoring.score_runs([new_root / "conditions" / f"mimo-{s}" for s in STRATEGIES])
        scoring_source = "offline rescore of current artifacts; active incidents may still be in progress"
    new = _rows(new_card, "mimo", selected)
    strategies = {}
    for strategy in STRATEGIES:
        old_rows = [old[(index, strategy)] for index in selected]
        new_rows = [new[(index, strategy)] for index in selected]
        pairs = [(old[(index, strategy)], new[(index, strategy)]) for index in selected]
        both = [(a, b) for a, b in pairs if a.get("status") == b.get("status") == "detected"]
        strategies[strategy] = {
            "historical_glm": _summary(old_rows),
            "reference_mimo": _summary(new_rows),
            "historical_glm_activity": _transcript_activity(old_root, "glm", strategy, old_rows),
            "reference_mimo_activity": _transcript_activity(new_root, "mimo", strategy, new_rows),
            "both_detected_physical_pairs": len(both),
            "both_scored_rca_pairs": sum(
                isinstance(a.get("rca_strict"), bool) and isinstance(b.get("rca_strict"), bool)
                for a, b in both
            ),
            "status_pairs": dict(Counter(f"{a.get('status')}/{b.get('status')}" for a, b in pairs)),
        }
    output: dict[str, Any] = {
        "selection_sha256": _digest(selection_path),
        "source_scorecard_sha256": _digest(old_score),
        "reference_scoring": scoring_source,
        "scorer_sha256": _digest(Path(scoring.__file__)),
        "scope": "20 selected original specs, 3 conditions per model; matched seeds/specifications, "
        "noncontemporaneous faults; no causal or model ranking conclusion.",
        "strategies": strategies,
        "per_fault": [
            {
                "index": index,
                "fault_id": s["fault_id"],
                "seed": s["seed"],
                "conditions": {
                    strategy: {"glm": old[(index, strategy)], "mimo": new[(index, strategy)]}
                    for strategy in STRATEGIES
                },
            }
            for index, s in selected.items()
        ],
    }
    if decision_batch is not None:
        batch = _load(decision_batch / "manifest.json")
        reviews = []
        for entry in batch["reviews"]:
            source = Path(entry["source"])
            name = source.parent.name
            if len(name) < 4 or not name[:3].isdigit():
                raise ValueError("invalid decision source incident")
            index = int(name[:3])
            if index not in selected or source.parent.name != f"{index:03d}-{selected[index]['fault_id']}":
                raise ValueError("decision review does not match selected spec")
            review_path = decision_batch / f"{entry['index']:03d}" / "review.json"
            review = _load(review_path) if review_path.exists() else None
            if review is not None:
                hashes = review.get("provenance") or {}
                if hashes.get("report_sha256") != _digest(source / "report.json") or hashes.get(
                    "transcript_sha256"
                ) != _digest(source / "transcript.jsonl"):
                    raise ValueError("decision provenance does not match reviewed artifacts")
            scored = old[(index, "tool_agent")]
            service = scored.get("field_service_primary")
            mechanism = scored.get("field_mechanism")
            fields_match = (
                service and mechanism if isinstance(service, bool) and isinstance(mechanism, bool) else None
            )
            reviews.append(
                {
                    "index": index,
                    "fault_id": selected[index]["fault_id"],
                    "state": entry["state"],
                    "assessment": review.get("assessment") if review else None,
                    "probabilities": review.get("probabilities") if review else None,
                    "offline_glm_tool_agent_status": scored.get("agent_status"),
                    "offline_glm_tool_schema_valid": scored.get("schema_valid"),
                    "offline_glm_tool_citations_valid": scored.get("citations_valid"),
                    "offline_glm_tool_field_service_primary": service,
                    "offline_glm_tool_field_mechanism": mechanism,
                    "offline_glm_tool_fields_both_match": fields_match,
                    "offline_glm_tool_rca_strict": scored.get("rca_strict"),
                    "offline_glm_tool_remediation": old[(index, "tool_agent")].get("remediation_correct"),
                }
            )
        if len(reviews) != 20 or len({r["index"] for r in reviews}) != 20:
            raise ValueError("decision batch must cover exactly 20 selected cases")
        reviewed = [r for r in reviews if r["assessment"] is not None]
        output["decision_shadow"] = {
            "planned_reviews": len(reviews),
            "reviewed_report_denominator": len(reviewed),
            "reviewed_offline_strict_rca": dict(
                Counter(str(r["offline_glm_tool_rca_strict"]) for r in reviewed)
            ),
            "reviewed_fields_both_match": dict(
                Counter(str(r["offline_glm_tool_fields_both_match"]) for r in reviewed)
            ),
            "strict_rca_semantics": (
                "Requires complete agent status, valid schema/citations, and both primary service "
                "and mechanism matches. A strict failure alone does not establish "
                "incorrect diagnostic fields."
            ),
            "reviews": reviews,
            "states": dict(Counter(r["state"] for r in reviews)),
            "assessment_counts": dict(
                Counter(str(r["assessment"]) for r in reviews if r["assessment"] is not None)
            ),
            "limitation": "Advisory only; reviewed selected reports, not ground truth. "
            "Assessment is not correctness or calibration.",
        }
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--old", type=Path, required=True)
    parser.add_argument("--new", type=Path, required=True)
    parser.add_argument("--selection", type=Path, required=True)
    parser.add_argument("--decision-batch", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = (
        json.dumps(
            analyze(args.old, args.new, args.selection, args.decision_batch), indent=2, allow_nan=False
        )
        + "\n"
    )
    if args.out:
        with args.out.open("x") as f:
            f.write(result)
    else:
        print(result, end="")


if __name__ == "__main__":
    main()

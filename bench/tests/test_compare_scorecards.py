"""Pairing and coverage behavior for the offline scorecard comparison."""

import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "compare_scorecards", Path(__file__).resolve().parents[2] / "scripts/compare_scorecards.py"
)
assert spec is not None and spec.loader is not None
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
compare = module.compare


def _row(condition: str, fault: str, seed: int, status: str, outcome: bool | None) -> dict:
    return {
        "config": {"id": condition},
        "fault_id": fault,
        "seed": seed,
        "status": status,
        "agent_expected": True,
        "ground_truth_available": True,
        "agent_status": "complete" if outcome is not None else "crashed",
        "rca_strict": outcome,
        "remediation_correct": outcome,
    }


def test_paired_coverage_and_terminal_failures() -> None:
    old = {
        "version": 1,
        "incidents": [
            _row("old", "a", 1, "detected", True),
            _row("old", "a", 2, "detected", None),
            _row("old", "b", 1, "detected", False),
            _row("old", "c", 1, "undetected", None),
            _row("old", "d", 1, "error", None),
            _row("old", "extra", 1, "detected", True),
        ],
    }
    new = {
        "version": 1,
        "incidents": [
            _row("new", "a", 1, "detected", False),
            _row("new", "a", 2, "detected", True),
            _row("new", "b", 1, "detected", True),
            _row("new", "c", 1, "detected", True),
            _row("new", "d", 1, "detected", True),
        ],
    }
    result = compare(old, new, "old", "new")
    assert result["coverage"]["matched"] == 5
    assert result["coverage"]["only_old"] == [{"fault_id": "extra", "seed": 1}]
    assert len(result["coverage"]["physical_excluded"]) == 1
    assert len(result["coverage"]["detection_excluded"]) == 1
    metric = result["strict_rca"]
    assert (metric["denominator"], metric["old_correct"], metric["new_correct"]) == (3, 1, 2)
    assert metric["difference_new_minus_old"] == pytest.approx(1 / 3)
    assert metric["fault_clusters"] == 2
    assert metric["exploratory_bootstrap_95"] == [-0.0, 1.0]
    assert result == compare(old, new, "old", "new")
    old["incidents"].append(old["incidents"][0])
    with pytest.raises(ValueError, match="duplicate"):
        compare(old, new, "old", "new")

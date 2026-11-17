"""Paired comparison and condition construction (offline)."""

import pytest

from pagerbench import agents
from pagerbench.__main__ import main
from pagerbench.compare import compare


def _row(cond, fault, seed, status, outcome):
    return {
        "condition": cond,
        "fault_id": fault,
        "seed": seed,
        "status": status,
        "ground_truth_available": True,
        "agent_status": "complete" if outcome is not None else "crashed",
        "rca_strict": outcome,
        "remediation_correct": outcome,
    }


def test_pairs_only_common_detected_incidents_and_counts_crashes_as_misses():
    card = {
        "incidents": [
            _row("a", "f1", 1, "detected", True),
            _row("a", "f1", 2, "detected", None),  # crashed: a miss
            _row("a", "f2", 1, "detected", False),
            _row("a", "f3", 1, "undetected", None),
            _row("a", "extra", 1, "detected", True),
            _row("b", "f1", 1, "detected", False),
            _row("b", "f1", 2, "detected", True),
            _row("b", "f2", 1, "detected", True),
            _row("b", "f3", 1, "detected", True),
        ]
    }
    result = compare(card, card, "a", "b")
    assert result["coverage"]["matched"] == 4
    assert result["coverage"]["only_a"] == [["extra", 1]]
    assert len(result["coverage"]["not_both_detected"]) == 1
    m = result["rca_strict"]
    assert (m["denominator"], m["a_correct"], m["b_correct"]) == (3, 1, 2)
    assert m["difference_b_minus_a"] == pytest.approx(1 / 3)
    assert m["fault_clusters"] == 2 and m["exploratory_bootstrap_95"] is not None
    assert result == compare(card, card, "a", "b")
    card["incidents"].append(card["incidents"][0])
    with pytest.raises(ValueError, match="duplicate"):
        compare(card, card, "a", "b")


def test_conditions_cross_models_and_strategies():
    conds = agents.conditions(
        backend="openrouter",
        models=["z-ai/glm-5.3-flash", "anthropic/claude-haiku-5.5"],
        strategies=["tool_agent", "single_prompt"],
        no_runbooks=True,
    )
    assert [c["id"] for c in conds] == [
        "glm-5.3-flash-tool_agent",
        "glm-5.3-flash-single_prompt",
        "glm-5.3-flash-tool_agent-no-runbooks",
        "claude-haiku-5.5-tool_agent",
        "claude-haiku-5.5-single_prompt",
        "claude-haiku-5.5-tool_agent-no-runbooks",
    ]
    with pytest.raises(ValueError, match="strategies"):
        agents.conditions(backend="anthropic", models=[None], strategies=["magic"], no_runbooks=False)


def test_cli_rejects_unknown_faults(capsys):
    with pytest.raises(SystemExit):
        main(["run", "--faults", "no-such-fault"])
    assert "unknown faults" in capsys.readouterr().err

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


def test_cli_rejects_spend_cap_without_per_response_cost(capsys, monkeypatch):
    from pagerbench import runner

    monkeypatch.setattr(runner, "run", lambda *a, **kw: pytest.fail("must not touch the lab"))
    with pytest.raises(SystemExit):
        main(["run", "--faults", "redis-paused", "--agent", "llm", "--max-cost-usd", "1"])
    assert "--max-cost-usd needs per-response cost" in capsys.readouterr().err


def test_agent_condition_defaults_match_recorded_study(monkeypatch):
    from pagerbench.__main__ import _parser

    a = _parser().parse_args(["run"])
    assert (a.deadline, a.max_tokens, a.max_request_cost_usd) == (120, 4096, 0.015)

    import pageragent

    built, budgets = [], []
    monkeypatch.setattr(
        pageragent, "make_model", lambda *args, **kw: built.append(kw) or pageragent.ScriptedModel([])
    )

    def fake_investigate(*args, **kw):
        budgets.append(kw["budget"])
        return {
            "status": "complete",
            "report": None,
            "usage": {},
            "error": None,
            "started_at": 0,
            "finished_at": 1,
        }

    monkeypatch.setattr(pageragent, "investigate", fake_investigate)
    capped, uncapped = (
        agents.conditions(
            backend="openrouter",
            models=[None],
            strategies=["tool_agent"],
            no_runbooks=False,
            max_llm_calls=20,
            max_request_cost_usd=per_request,
        )[0]
        for per_request in (0.015, None)
    )
    assert capped["deadline_s"] == 120 and capped["max_tokens"] == 4096
    assert capped["max_cost_usd"] == pytest.approx(0.3) and uncapped["max_cost_usd"] is None
    for config in (capped, uncapped):
        agents.make_agent_fn(config)([], None, "i")
    assert built == [{"max_tokens": 4096, "allow_provider_fallbacks": False}] * 2
    assert (budgets[0].max_cost_usd, budgets[0].max_request_cost_usd) == (pytest.approx(0.3), 0.015)
    assert (budgets[1].max_cost_usd, budgets[1].max_request_cost_usd) == (None, None)
    assert budgets[0].max_llm_calls == 20

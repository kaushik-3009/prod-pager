"""Runner behaviour against a faked lab: no Docker, no model calls, no sleeping."""

import json
from dataclasses import replace
from types import SimpleNamespace

import pytest

from pagerbench import runner
from pagerbench.scoring import score_runs

PAGE = {"status": "firing", "labels": {"alertname": "GatewayErrorBudgetBurnFast", "severity": "critical"}}


class Clock:
    """Virtual time: sleep advances the clock instantly."""

    def __init__(self):
        self.now = 1_000_000.0

    def time(self):
        return self.now

    def sleep(self, s):
        self.now += max(s, 0.01)

    strftime = staticmethod(lambda fmt, t=None: "2026-01-01T00:00:00Z")
    gmtime = staticmethod(lambda: None)


class Load:
    def __init__(self, profile, log_path):
        pass

    def alive(self):
        return True

    def stop(self):
        pass


@pytest.fixture
def lab(monkeypatch):
    """Fake stack: healthy gate, a page appears right after injection, faults are no-ops."""
    state = {"injected": False, "reverted": 0, "tempo": 0}
    monkeypatch.setattr(runner, "time", Clock())
    monkeypatch.setattr(runner.stack, "reset", lambda **kw: None)
    monkeypatch.setattr(runner.stack, "Load", Load)
    monkeypatch.setattr(runner.stack, "health_gate", lambda: SimpleNamespace(ok=True, waited_s=30, reason=""))
    monkeypatch.setattr(runner.stack, "sink_alerts", lambda: [PAGE] if state["injected"] else [])
    monkeypatch.setattr(runner, "snapshot", lambda: {})
    monkeypatch.setattr(
        runner.stack, "backend_restarts", lambda: {"prometheus": 0, "loki": 0, "tempo": state["tempo"]}
    )
    faults = {}
    for fid, real in runner.BY_ID.items():
        faults[fid] = SimpleNamespace(
            id=fid,
            truth=real.truth,
            expected_alerts=real.expected_alerts,
            inject=lambda ctx: state.update(injected=True),
            revert=lambda ctx: state.update(injected=False, reverted=state["reverted"] + 1),
        )
    monkeypatch.setattr(runner, "BY_ID", faults)
    monkeypatch.setattr(runner, "plan", lambda *a: [replace(s, noise=()) for s in PLAN(*a)])
    return state


PLAN = runner.plan


def agent_writing(status, cost, seen, error=None):
    def fn(alerts, out, incident_id):
        # I3: ground truth must not exist anywhere in the incident while an agent runs.
        seen.append((out.name, (out.parents[1] / "ground_truth.json").exists(), alerts))
        run = {"status": status, "usage": {"cost_usd": cost}, "error": error}
        (out / "run.json").write_text(json.dumps(run))
        return {"status": status, "usage": {"cost_usd": cost, "llm_calls": 1}}

    return fn


def crashing(alerts, out, incident_id):
    raise RuntimeError("provider 502")


def test_dead_load_generator_is_an_error_without_injection(lab, monkeypatch, tmp_path):
    class Dead(Load):
        def alive(self):
            return False

    monkeypatch.setattr(runner.stack, "Load", Dead)
    spec = runner.plan(["flag-new-pricing"], 1, 41)[0]
    result = runner.run_incident(spec, tmp_path, hold_s=0, detect_timeout_s=1, log=lambda _: None)
    assert result.status == "error" and "during warm-up" in result.error
    assert not lab["injected"] and lab["reverted"] == 0
    assert json.loads((tmp_path / "incidents" / spec.name / "result.json").read_text())["status"] == "error"


def test_every_condition_runs_on_the_same_fault_and_failures_are_kept(lab, tmp_path):
    seen = []
    conds = [
        runner.Condition({"id": "ok", "model": "m"}, agent_writing("complete", 0.01, seen)),
        runner.Condition({"id": "boom", "model": "m"}, crashing),
        runner.Condition({"id": "slow", "model": "m"}, agent_writing("deadline_exceeded", 0.02, seen)),
    ]
    spec = runner.plan(["flag-new-pricing"], 1, 41)[0]
    res = runner.run_incident(
        spec, tmp_path, hold_s=0, detect_timeout_s=60, conditions=conds, log=lambda _: None
    )
    d = tmp_path / "incidents" / spec.name
    assert res.status == "detected" and lab["reverted"] == 1
    assert {k: v["status"] for k, v in res.conditions.items()} == {
        "ok": "complete",
        "boom": "crashed",
        "slow": "deadline_exceeded",
    }
    assert "provider 502" in (d / "conditions" / "boom" / "error.txt").read_text()
    assert sorted(p.name for p in (d / "conditions").iterdir()) == ["boom", "ok", "slow"]
    assert seen and all(not truth_visible and alerts == [PAGE] for _, truth_visible, alerts in seen)
    assert (d / "ground_truth.json").is_file()
    saved = json.loads((d / "result.json").read_text())
    assert set(saved["conditions"]) == {"ok", "boom", "slow"}


def test_spend_cap_stops_further_conditions_and_incidents(lab, tmp_path):
    seen = []
    conds = [
        runner.Condition({"id": "a", "model": "m"}, agent_writing("complete", 0.02, seen)),
        runner.Condition({"id": "b", "model": "m"}, agent_writing("complete", 0.02, seen)),
    ]
    out = tmp_path / "run"
    runner.run(
        ["flag-new-pricing", "redis-paused"],
        reps=1,
        seed=7,
        out_dir=out,
        hold_s=0,
        detect_timeout_s=60,
        conditions=conds,
        max_cost_usd=0.01,
        log=lambda _: None,
    )
    rows = [json.loads(line) for line in (out / "results.jsonl").read_text().splitlines()]
    assert len(seen) == 1
    first, second = rows
    assert sorted(s["status"] for s in first["conditions"].values()) == ["complete", "unrun"]
    assert second["status"] == "unrun" and "spend cap" in second["error"]
    assert json.loads((out / "spend.json").read_text())["spent_usd"] == pytest.approx(0.02)

    card = score_runs([out])
    by_cond = {g["condition"]: g["metrics"] for g in card["groups"]}
    # The unrun condition on a detected incident is still an attempt (scored as a miss).
    assert by_cond["a"]["rca_strict"]["denominator"] == 1
    assert by_cond["b"]["rca_strict"]["denominator"] == 1
    assert by_cond["b"]["agent_status_counts"] == {"unrun": 1}
    assert by_cond["a"]["counts"]["unrun"] == 1  # the incident never run


def test_unknown_cost_under_a_cap_stops_the_run(tmp_path):
    ledger = runner.SpendLedger(cap_usd=5)
    (tmp_path / "transcript.jsonl").write_text(
        json.dumps({"kind": "request_attempt"}) + "\n" + json.dumps({"kind": "llm", "usage": {}}) + "\n"
    )
    ledger.add(runner.investigation_cost(tmp_path))
    assert ledger.exhausted() and "unknown cost" in ledger.exhausted()
    assert runner.investigation_cost(tmp_path / "missing") == 0.0
    assert runner.SpendLedger().exhausted() is None


def _run_two_incidents(out, conds, max_cost_usd=None):
    runner.run(
        ["flag-new-pricing", "redis-paused"],
        reps=1,
        seed=7,
        out_dir=out,
        hold_s=0,
        detect_timeout_s=60,
        conditions=conds,
        max_cost_usd=max_cost_usd,
        log=lambda _: None,
    )
    return [json.loads(line) for line in (out / "results.jsonl").read_text().splitlines()]


@pytest.mark.parametrize(
    "status,error,reason",
    [
        (
            "failed",
            {"type": "ModelError", "status_code": 402, "message": "HTTP 402"},
            "out of credits (HTTP 402)",
        ),
        ("cancelled", None, "cancelled"),
    ],
)
def test_out_of_credits_or_cancel_stops_the_run(lab, tmp_path, status, error, reason):
    seen = []
    conds = [
        runner.Condition({"id": "a", "model": "m"}, agent_writing(status, 0.0, seen, error)),
        runner.Condition({"id": "b", "model": "m"}, agent_writing("complete", 0.0, seen)),
    ]
    first, second = _run_two_incidents(tmp_path / "run", conds)
    assert len(seen) == 1
    statuses = {k: v["status"] for k, v in first["conditions"].items()}
    assert statuses == {"a": status, "b": "unrun"}
    assert first["conditions"]["b"]["error"] == reason
    assert second["status"] == "unrun" and second["error"] == reason


def test_spend_cap_reserves_each_conditions_worst_case(lab, tmp_path):
    seen = []
    conds = [
        runner.Condition(
            {"id": "a", "model": "m", "max_cost_usd": 0.03}, agent_writing("complete", 0.03, seen)
        ),
        runner.Condition(
            {"id": "b", "model": "m", "max_cost_usd": 0.03}, agent_writing("complete", 0.01, seen)
        ),
    ]
    first, second = _run_two_incidents(tmp_path / "run", conds, max_cost_usd=0.05)
    assert len(seen) == 1  # 0.03 spent + 0.03 reserved would exceed 0.05
    assert first["conditions"]["b"]["status"] == "unrun" and "spend cap" in first["conditions"]["b"]["error"]
    assert second["status"] == "unrun" and "spend cap" in second["error"]


def test_backend_restart_during_an_incident_is_recorded(lab, tmp_path):
    def agent(alerts, out, incident_id):
        lab["tempo"] += 1  # Tempo dies while this condition investigates
        return {"status": "complete", "usage": {"cost_usd": 0.0, "llm_calls": 1}}

    spec = runner.plan(["flag-new-pricing"], 1, 41)[0]
    conds = [runner.Condition({"id": "a", "model": "m"}, agent)]
    res = runner.run_incident(
        spec, tmp_path, hold_s=0, detect_timeout_s=60, conditions=conds, log=lambda _: None
    )
    assert res.backend_restarts == {"tempo": 1}
    saved = json.loads((tmp_path / "incidents" / spec.name / "result.json").read_text())
    assert saved["backend_restarts"] == {"tempo": 1}


def test_no_backend_restart_records_nothing(lab, tmp_path):
    spec = runner.plan(["flag-new-pricing"], 1, 41)[0]
    res = runner.run_incident(spec, tmp_path, hold_s=0, detect_timeout_s=60, log=lambda _: None)
    assert res.status == "detected" and res.backend_restarts == {}

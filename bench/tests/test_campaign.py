import json
from dataclasses import asdict

import pytest

from pagerbench import campaign, runner


def test_paired_campaign_keeps_truth_from_agents_and_refuses_overwrite(tmp_path, monkeypatch):
    seen = []

    def factory(condition, ledger):
        def agent(alerts, out, incident_id):
            assert alerts == [{"alert": "page"}]
            assert not (out.parent / "ground_truth.json").exists()
            seen.append(condition["id"])
            return {"status": "failed"}

        return agent

    def fake_run(spec, out_dir, *, hold_s, detect_timeout_s, agent):
        d = out_dir / "incidents" / f"{spec.index:03d}-{spec.fault_id}"
        d.mkdir(parents=True)
        (d / "spec.json").write_text(json.dumps(asdict(spec), default=str))
        (d / "ground_truth.json").write_text(json.dumps({"service": "secret"}))
        result = runner.IncidentResult(status="detected", agent=agent([{"alert": "page"}], d / "agent", "id"))
        (d / "result.json").write_text(json.dumps(asdict(result)))
        return result

    monkeypatch.setattr(runner, "run_incident", fake_run)
    out = tmp_path / "campaign"
    kwargs = dict(fault_ids=[campaign.PORTABLE_FAULTS[0]], reps=1, seed=2, out_dir=out, agent_factory=factory)
    card = campaign.run_campaign(**kwargs)
    assert len(seen) == 6
    assert len(card["incidents"]) == 6
    assert all(row["attempted"] for row in card["incidents"])
    assert all(row["ground_truth_available"] for row in card["incidents"])
    with pytest.raises(FileExistsError):
        campaign.run_campaign(**kwargs)
    campaign.run_campaign(**kwargs, resume=True)
    assert len(seen) == 6


def test_ledger_keeps_unknown_charges_and_rejects_overspend(tmp_path):
    ledger = campaign.BudgetLedger(tmp_path / "budget.sqlite", 0.02)
    request = ledger.reserve(0.01)
    ledger.settle(request, None)
    request = ledger.reserve(0.01)
    ledger.settle(request, 0.005)
    with pytest.raises(RuntimeError, match="budget exhausted"):
        ledger.reserve(0.01)
    ledger.close()


def test_cancellation_stops_remaining_conditions_and_faults(tmp_path, monkeypatch):
    calls = []

    def factory(condition, ledger):
        def agent(alerts, out, incident_id):
            calls.append(condition["id"])
            return {"status": "cancelled"}

        return agent

    def fake_run(spec, out_dir, *, hold_s, detect_timeout_s, agent):
        d = out_dir / "incidents" / f"{spec.index:03d}-{spec.fault_id}"
        d.mkdir(parents=True)
        (d / "ground_truth.json").write_text('{"service":"secret"}')
        result = runner.IncidentResult(status="detected", agent=agent([], d / "agent", "id"))
        (d / "result.json").write_text(json.dumps(asdict(result)))
        return result

    monkeypatch.setattr(runner, "run_incident", fake_run)
    card = campaign.run_campaign(
        [campaign.PORTABLE_FAULTS[0]], reps=2, seed=3, out_dir=tmp_path / "run", agent_factory=factory
    )
    assert calls and len(calls) == 1
    assert card["abort_reason"] == "cancelled"
    assert sum(row["agent_status"] == "cancelled" for row in card["incidents"]) == 1
    assert sum(row["agent_status"] == "not_started" for row in card["incidents"]) == 5
    assert sum(row["status"] == "unrun" for row in card["incidents"]) == 6

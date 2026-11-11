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


def _reserve_in_process(path, output):
    ledger = campaign.BudgetLedger(path, 0.01)
    try:
        ledger.reserve(0.01)
        output.put("reserved")
    except RuntimeError:
        output.put("rejected")
    finally:
        ledger.close()


def test_concurrent_processes_cannot_overreserve(tmp_path):
    import multiprocessing

    path = tmp_path / "budget.sqlite"
    campaign.BudgetLedger(path, 0.01).close()
    ctx = multiprocessing.get_context("spawn")
    output = ctx.Queue()
    workers = [ctx.Process(target=_reserve_in_process, args=(path, output)) for _ in range(2)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(10)
        assert worker.exitcode == 0
    assert sorted(output.get(timeout=2) for _ in workers) == ["rejected", "reserved"]


def test_parallel_workers_record_unavailable_without_calls(tmp_path):
    path = tmp_path / "budget.sqlite"
    ledger = campaign.BudgetLedger(path, 1)
    for provider in ("morph", "anthropic"):
        for _ in range(3):
            ledger.observe(True, provider)
    ledger.close()
    results, cancelled = campaign._parallel_wave(
        [campaign.CONDITIONS[0], campaign.CONDITIONS[3]], [], "id", tmp_path, "000-fault", path, 1
    )
    assert not cancelled
    assert len(results) == 2
    assert all(result["status"] == "unavailable" for result in results.values())
    assert all(
        result["campaign_timing"]["finished_at"] >= result["campaign_timing"]["started_at"]
        for result in results.values()
    )


def _stuck_worker(*args):
    import time

    time.sleep(10)


def test_worker_watchdog_kills_stuck_process_and_marks_unknown(tmp_path):
    import time

    path = tmp_path / "budget.sqlite"
    campaign.BudgetLedger(path, 1).close()
    condition = {**campaign.CONDITIONS[0], "deadline_s": 0.1}
    started = time.monotonic()
    results, cancelled = campaign._parallel_wave(
        [condition],
        [],
        "id",
        tmp_path,
        "000-fault",
        path,
        1,
        setup_grace_s=0,
        worker_target=_stuck_worker,
    )
    assert time.monotonic() - started < 5
    assert not cancelled
    assert results[condition["id"]]["status"] == "deadline_exceeded"
    assert results[condition["id"]]["billing_uncertain"]


def test_open_provider_circuit_stays_latched_after_inflight_success(tmp_path):
    ledger = campaign.BudgetLedger(tmp_path / "budget.sqlite", 1)
    for _ in range(3):
        ledger.observe(True, "morph")
    ledger.observe(False, "morph")
    assert not ledger.provider_available("morph")
    assert ledger.provider_available("anthropic")
    ledger.close()


def test_model_visible_tool_schema_hashes_include_submit_report():
    import hashlib

    from pageragent import graph
    from pageragent.llm import ScriptedModel
    from pageragent.prompts import SYSTEM
    from pageragent.registry import build_tools

    inv = graph.Investigator(ScriptedModel([]), build_tools(), SYSTEM, graph.Budget(), graph.Transcript(None))
    report = [definition for definition in inv.tool_defs if definition["name"] == graph.REPORT_TOOL]
    assert len(report) == 1

    def digest(definitions):
        return hashlib.sha256(json.dumps(definitions, sort_keys=True).encode()).hexdigest()

    agent = campaign._tool_metadata(campaign.CONDITIONS[0])
    baseline = campaign._tool_metadata(campaign.CONDITIONS[1])
    assert agent["tool_schema_sha256"] == digest(inv.tool_defs)
    assert baseline["tool_schema_sha256"] == digest(report)
    assert agent["tool_schema_sha256"] != baseline["tool_schema_sha256"]
    assert agent["evidence_tool_registry_sha256"] == baseline["evidence_tool_registry_sha256"]

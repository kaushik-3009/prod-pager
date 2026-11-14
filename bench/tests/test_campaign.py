import json
from dataclasses import asdict
from pathlib import Path

import pytest

from pagerbench import campaign, runner


@pytest.fixture(autouse=True)
def isolated_campaign_project(tmp_path, monkeypatch):
    """Mock campaign tests must never contend for the real lab's project lock."""
    monkeypatch.setattr(campaign.sh, "PROJECT", f"offline-test-{tmp_path.name}")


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


def test_circuit_counts_structured_429_across_neutral_failures(tmp_path, monkeypatch):
    from pageragent.openrouter import OpenRouterError
    from pagerbench import __main__ as cli

    class StatusError(Exception):
        def __init__(self, status_code):
            self.status_code = status_code

    class FakeModel:
        name = "test"
        max_attempts = 1
        max_tokens = 4096

        def __init__(self):
            self.errors = iter(
                [
                    OpenRouterError("limited", status_code=429),
                    ConnectionError("transport 429 in text only"),
                    StatusError(429),  # Same structured attribute as the Anthropic SDK.
                    OpenRouterError("limited", status_code=429),
                ]
            )

        def create(self, system, messages, tools):
            raise next(self.errors)

    monkeypatch.setattr(cli, "_claude_agent", lambda cfg, model_transform: model_transform(FakeModel()))
    ledger = campaign.BudgetLedger(tmp_path / "budget.sqlite", 1)
    condition = campaign._condition_configs(10, 120, 1)[0]
    model = campaign._safe_factory(condition, ledger)
    for expected_failures in (1, 1, 2, 3):
        with pytest.raises((OpenRouterError, ConnectionError, StatusError)):
            model.create("system", [], [])
        failures = ledger.db.execute(
            "SELECT failures FROM provider_circuit WHERE provider=?", (condition["providers"],)
        ).fetchone()[0]
        assert failures == expected_failures
    assert not ledger.provider_available(condition["providers"])
    assert (
        ledger.db.execute("SELECT COUNT(*) FROM requests WHERE state='unknown' AND charge=bound").fetchone()[
            0
        ]
        == 4
    )
    ledger.close()


def test_matched_plan_reconstructs_and_refuses_tampering(tmp_path, monkeypatch):
    import hashlib
    import importlib.util
    import random

    from pagerbench import noise, stack

    # Import the isolated script from the same temporary checkout as the test.
    script = Path(__file__).resolve().parents[2] / "scripts" / "run_matched_campaign.py"
    module_spec = importlib.util.spec_from_file_location("matched_campaign", script)
    assert module_spec and module_spec.loader
    matched = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(matched)
    source = tmp_path / "source"
    source.mkdir()
    cfg = {
        "faults": [campaign.PORTABLE_FAULTS[0]],
        "reps": 100,
        "seed": 77,
        "budget_usd": 10,
        "max_llm_calls": 30,
        "deadline_s": 120,
        "hold_s": 20,
        "detect_timeout_s": 360,
        "parallel_conditions": 2,
        "worker_watchdog_grace_s": 30,
    }
    conditions = campaign._condition_configs(30, 120, 2)
    specs = runner.plan(cfg["faults"], 100, 77)
    data = [asdict(s) for s in specs]
    (source / "manifest.json").write_text(json.dumps({"args": cfg, "incidents": data}))
    (source / "campaign.json").write_text(json.dumps({"args": cfg, "conditions": conditions}))
    rows = [
        {
            "index": s.index,
            "fault_id": s.fault_id,
            "seed": s.seed,
            "status": "detected",
            "config": {"id": c["id"]},
        }
        for s in specs
        for c in conditions
    ]
    card = source / "scorecard.json"
    card.write_text(json.dumps({"abort_reason": None, "incidents": rows}))
    target = specs[3]
    d = source / "physics" / "incidents" / f"{target.index:03d}-{target.fault_id}"
    d.mkdir(parents=True)
    (d / "spec.json").write_text(json.dumps(asdict(target)))
    order = [c["id"] for c in conditions]
    random.Random(77).shuffle(order)
    shift = target.index % 6
    order = order[shift:] + order[:shift]
    (d / "result.json").write_text(json.dumps({"status": "detected", "agent": {"condition_order": order}}))

    def digest(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    selection = {
        "criterion": "predeclared subset",
        "intervention": "example",
        "campaign_budget_usd": 2,
        "selected_indices": [target.index],
        **{f"source_{k}_sha256": digest(source / f"{k}.json") for k in ("manifest", "campaign", "scorecard")},
    }
    selected_file = tmp_path / "selection.json"
    selected_file.write_text(json.dumps(selection, indent=2) + "\n")
    loaded, original, metadata, files = matched.load_plan(source, selected_file)
    assert loaded == [target] and original["seed"] == 77
    assert isinstance(loaded[0].load, stack.LoadProfile) and all(
        isinstance(n, noise.Noise) for n in loaded[0].noise
    )
    assert files["selection.json"] == selected_file.read_bytes()
    assert metadata["selection"]["campaign_budget_usd"] == 2

    campaign_path = source / "campaign.json"
    original_campaign = campaign_path.read_bytes()
    changed = json.loads(original_campaign)
    changed["conditions"][0]["prompt_sha256"] = "a" * 64
    campaign_path.write_text(json.dumps(changed))
    selection["source_campaign_sha256"] = digest(campaign_path)
    selected_file.write_text(json.dumps(selection))
    with pytest.raises(ValueError, match="undeclared source hash drift"):
        matched.load_plan(source, selected_file)
    selection["allowed_changed_hashes"] = ["prompt_sha256"]
    selection["expected_current_hashes"] = {
        c["id"]: {"prompt_sha256": c["prompt_sha256"]} for c in conditions
    }
    selected_file.write_text(json.dumps(selection))
    matched.load_plan(source, selected_file)
    selection["expected_current_hashes"][conditions[0]["id"]]["prompt_sha256"] = "b" * 64
    selected_file.write_text(json.dumps(selection))
    with pytest.raises(ValueError, match="expected_current_hashes"):
        matched.load_plan(source, selected_file)
    del selection["allowed_changed_hashes"]
    del selection["expected_current_hashes"]
    campaign_path.write_bytes(original_campaign)
    selection["source_campaign_sha256"] = digest(campaign_path)
    selected_file.write_bytes(files["selection.json"])

    def fake_run(spec, out_dir, *, hold_s, detect_timeout_s, agent):
        provenance = out_dir.parent / "provenance"
        assert (provenance / "selection.json").read_bytes() == files["selection.json"]
        assert (provenance / "source_manifest.json").read_bytes() == files["source_manifest.json"]
        assert spec == target
        return runner.IncidentResult(status="undetected")

    monkeypatch.setattr(runner, "run_incident", fake_run)
    followup = tmp_path / "followup"
    campaign.run_campaign(
        cfg["faults"],
        reps=100,
        seed=77,
        out_dir=followup,
        budget_usd=2,
        max_llm_calls=30,
        deadline_s=120,
        parallel_conditions=2,
        planned_specs=loaded,
        selection_metadata=metadata,
        selection_files=files,
    )
    assert json.loads((followup / "manifest.json").read_text())["incidents"] == [
        json.loads(json.dumps(asdict(target)))
    ]
    selection["campaign_budget_usd"] = float("nan")
    selected_file.write_text(json.dumps(selection))
    with pytest.raises(ValueError, match="campaign_budget_usd"):
        matched.load_plan(source, selected_file)
    selection["campaign_budget_usd"] = 2
    selected_file.write_text(json.dumps(selection))
    (d / "result.json").write_text(
        json.dumps({"status": "detected", "agent": {"condition_order": list(reversed(order))}})
    )
    with pytest.raises(ValueError, match="condition order"):
        matched.load_plan(source, selected_file)
    (d / "result.json").write_text(json.dumps({"status": "detected", "agent": {"condition_order": order}}))
    selection["selected_indices"] = [target.index, target.index]
    selected_file.write_text(json.dumps(selection))
    with pytest.raises(ValueError, match="distinct"):
        matched.load_plan(source, selected_file)
    selection["selected_indices"] = [target.index]
    selection["source_manifest_sha256"] = "bad"
    selected_file.write_text(json.dumps(selection))
    with pytest.raises(ValueError, match="source_manifest_sha256"):
        matched.load_plan(source, selected_file)
    selection["source_manifest_sha256"] = digest(source / "manifest.json")
    selected_file.write_text(json.dumps(selection))
    (d / "spec.json").write_text("{}")
    with pytest.raises(ValueError, match="physical specification"):
        matched.load_plan(source, selected_file)
    (d / "spec.json").write_text(json.dumps(asdict(target)))
    rows[0]["status"] = "unrun"
    card.write_text(json.dumps({"abort_reason": None, "incidents": rows}))
    selection["source_scorecard_sha256"] = digest(card)
    selected_file.write_text(json.dumps(selection))
    with pytest.raises(ValueError, match="status"):
        matched.load_plan(source, selected_file)


def test_402_stop_requires_ack_and_resume_skips_prior_attempt(tmp_path, monkeypatch):
    out = tmp_path / "campaign402"
    physical_calls = []
    agent_calls = []

    def factory(condition, ledger):
        def agent(alerts, path, incident_id):
            agent_calls.append(incident_id)
            if len(physical_calls) == 1:
                request = ledger.reserve(0.01, "morph")
                ledger.settle(request, None, http_402=True)
                ledger.observe(True, "anthropic")
                ledger.observe(True, "anthropic")
                ledger.observe(True, "anthropic")
                return {"status": "crashed", "error": "HTTP 402"}
            return {"status": "complete"}

        return agent

    def fake_run(spec, out_dir, *, hold_s, detect_timeout_s, agent):
        physical_calls.append(spec.index)
        d = out_dir / "incidents" / f"{spec.index:03d}-{spec.fault_id}"
        d.mkdir(parents=True)
        result = runner.IncidentResult(status="detected", agent=agent([], d / "agent", "id"))
        (d / "result.json").write_text(json.dumps(asdict(result)))
        return result

    monkeypatch.setattr(runner, "run_incident", fake_run)
    kwargs = dict(fault_ids=[campaign.PORTABLE_FAULTS[0]], reps=2, seed=2, out_dir=out, agent_factory=factory)
    first = campaign.run_campaign(**kwargs)
    assert first["abort_reason"] == "provider HTTP 402"
    assert physical_calls == [0] and len(agent_calls) == 1
    with pytest.raises(RuntimeError, match="explicit acknowledgement"):
        campaign.run_campaign(**kwargs, resume=True)
    assert physical_calls == [0]
    resumed = campaign.run_campaign(**kwargs, resume=True, acknowledge_402="funding restored")
    assert resumed["abort_reason"] is None and physical_calls == [0, 1]
    ledger = campaign.BudgetLedger(out / "budget.sqlite", 10)
    assert ledger.db.execute("SELECT state,charge,bound FROM requests").fetchone() == ("unknown", 0.01, 0.01)
    assert not ledger.provider_available("anthropic")
    assert ledger.db.execute("SELECT event FROM campaign_stop_events ORDER BY id").fetchall() == [
        ("stop",),
        ("acknowledge",),
    ]
    ledger.close()


def test_402_stop_blocks_reservation_and_ack_requires_resume(tmp_path):
    ledger = campaign.BudgetLedger(tmp_path / "budget.sqlite", 1)
    request = ledger.reserve(0.01)
    ledger.settle(request, None, http_402=True)
    with pytest.raises(RuntimeError, match="HTTP 402"):
        ledger.reserve(0.01)
    with pytest.raises(ValueError, match="must not be empty"):
        ledger.acknowledge_402(" ")
    ledger.close()
    with pytest.raises(ValueError, match="requires --resume"):
        campaign.run_campaign(
            [campaign.PORTABLE_FAULTS[0]], reps=1, seed=1, out_dir=tmp_path / "out", acknowledge_402="ok"
        )


def test_campaign_lock_refuses_second_parent(tmp_path):
    import fcntl

    out = tmp_path / "locked"
    with (tmp_path / ".locked.campaign.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(RuntimeError, match="running parent"):
            campaign.run_campaign([campaign.PORTABLE_FAULTS[0]], reps=1, seed=1, out_dir=out)
    assert not out.exists()


def test_lab_lock_refuses_different_output_and_context(tmp_path, monkeypatch):
    import fcntl
    import hashlib
    import os

    project = "pager-test-" + tmp_path.name
    monkeypatch.setattr(campaign.sh, "PROJECT", project)
    path = Path("/tmp") / f"pager-campaign-{os.getuid()}-{hashlib.sha256(project.encode()).hexdigest()}.lock"
    with path.open("a") as first_parent:
        fcntl.flock(first_parent, fcntl.LOCK_EX | fcntl.LOCK_NB)
        monkeypatch.setenv("DOCKER_CONTEXT", "different-context-same-lab")
        with pytest.raises(RuntimeError, match="running parent for this lab"):
            campaign.run_campaign([campaign.PORTABLE_FAULTS[0]], reps=1, seed=1, out_dir=tmp_path / "other")
    assert not (tmp_path / "other").exists()


def test_http_402_from_model_stops_ledger_and_parallel_later_waves(tmp_path, monkeypatch):
    from pageragent.openrouter import OpenRouterError
    from pagerbench import __main__ as cli

    class FakeModel:
        name = "test"
        max_attempts = 1
        max_tokens = 4096

        def create(self, system, messages, tools):
            raise OpenRouterError("provider rejected billing", status_code=402)

    monkeypatch.setattr(cli, "_claude_agent", lambda cfg, model_transform: model_transform(FakeModel()))
    ledger = campaign.BudgetLedger(tmp_path / "ledger.sqlite", 1)
    guarded = campaign._safe_factory(campaign._condition_configs(30, 120, 1)[0], ledger)
    with pytest.raises(OpenRouterError):
        guarded.create("system", [], [])
    assert ledger.stop_reason() == "provider HTTP 402"
    assert ledger.db.execute("SELECT state,charge,bound FROM requests").fetchone() == ("unknown", 0.01, 0.01)
    ledger.close()

    waves = []

    def fake_wave(wave, alerts, incident_id, out_dir, name, ledger_path, budget_usd):
        waves.append([c["id"] for c in wave])
        worker_ledger = campaign.BudgetLedger(ledger_path, budget_usd)
        request = worker_ledger.reserve(0.01)
        worker_ledger.settle(request, None, http_402=True)
        worker_ledger.close()
        return {c["id"]: {"status": "crashed"} for c in wave}, False

    def fake_run(spec, out_dir, *, hold_s, detect_timeout_s, agent):
        d = out_dir / "incidents" / f"{spec.index:03d}-{spec.fault_id}"
        d.mkdir(parents=True)
        result = runner.IncidentResult(status="detected", agent=agent([], d / "agent", "id"))
        (d / "result.json").write_text(json.dumps(asdict(result)))
        return result

    monkeypatch.setattr(campaign, "_parallel_wave", fake_wave)
    monkeypatch.setattr(runner, "run_incident", fake_run)
    card = campaign.run_campaign(
        [campaign.PORTABLE_FAULTS[0]], reps=2, seed=3, out_dir=tmp_path / "parallel", parallel_conditions=2
    )
    assert len(waves) == 1 and len(waves[0]) == 2
    assert card["abort_reason"] == "provider HTTP 402"
    assert sum(row["agent_status"] == "not_started" for row in card["incidents"]) == 4


def test_explicit_mimo_conditions_and_dynamic_route_circuit(tmp_path):
    profile = {
        "id": "mimo-tool_agent",
        "backend": "openrouter",
        "model": "xiaomi/mimo-v2.6-flash",
        "providers": "darkbloom,xiaomi,deepinfra",
        "strategy": "tool_agent",
        "runbooks": True,
        "effort": "medium",
        "max_completion_tokens": 4096,
        "max_request_bytes": 65536,
        "max_request_cost_usd": 0.011,
        "max_cost_usd": 0.33,
        "http_attempts_per_call": 1,
    }
    conditions = campaign._condition_configs(30, 120, 2, [profile])
    assert conditions[0]["provider_fallbacks"] is True
    assert conditions[0]["max_request_cost_usd"] == 0.011
    ledger = campaign.BudgetLedger(tmp_path / "route.sqlite", 1)
    route = conditions[0]["providers"]
    for _ in range(3):
        ledger.observe(True, route)
    assert not ledger.provider_available(route)
    with pytest.raises(RuntimeError, match="429"):
        ledger.reserve(0.011, route)
    assert ledger.provider_available("morph")
    ledger.close()
    with pytest.raises(ValueError, match="unsupported MiMo"):
        campaign._condition_configs(30, 120, 2, [{**profile, "max_request_cost_usd": 0.001}])

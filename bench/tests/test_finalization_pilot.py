import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest


@pytest.fixture
def pilot():
    path = Path(__file__).resolve().parents[2] / "scripts" / "run_finalization_pilot.py"
    spec = importlib.util.spec_from_file_location("finalization_pilot", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _ledger(path, charge, state="measured", stop=None):
    with sqlite3.connect(path) as db:
        db.execute(
            "CREATE TABLE requests (id INTEGER PRIMARY KEY, bound REAL, charge REAL, "
            "state TEXT, provider TEXT)"
        )
        db.execute("INSERT INTO requests VALUES (1, 0.011, ?, ?, 'approved-route')", (charge, state))
        db.execute("CREATE TABLE campaign_stop (id INTEGER PRIMARY KEY, reason TEXT)")
        if stop:
            db.execute("INSERT INTO campaign_stop VALUES (1, ?)", (stop,))


def _liquid_fixture(root, source, specs):
    root.mkdir()
    paths = [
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
        for s in specs
    ]
    prior = [0.001]
    (root / "selection.json").write_text(json.dumps({"paths": paths, "prior_charges": prior}))
    reviews = [
        {
            "index": i,
            "source": path,
            "state": "complete" if i == 0 else "missing_report",
            "reserved_usd": 0.005 if i == 0 else 0.0,
            "cost_usd": 0.002 if i == 0 else 0.0,
            "error": None,
        }
        for i, path in enumerate(paths)
    ]
    (root / "manifest.json").write_text(
        json.dumps({"prior_charges": prior, "charged_or_reserved_usd": 0.003, "reviews": reviews})
    )
    with sqlite3.connect(root / "batch.sqlite") as db:
        db.execute(
            "CREATE TABLE reviews (idx INTEGER PRIMARY KEY, source TEXT, state TEXT, "
            "reserved REAL, cost REAL, error TEXT)"
        )
        db.executemany(
            "INSERT INTO reviews VALUES (?, ?, ?, ?, ?, ?)",
            [
                (r["index"], r["source"], r["state"], r["reserved_usd"], r["cost_usd"], r["error"])
                for r in reviews
            ],
        )


def test_budget_preflight_keeps_unknown_and_rejects_unsafe_prior(tmp_path, pilot):
    source = tmp_path / "reference"
    source.mkdir()
    paths = [source / "budget.sqlite", tmp_path / "m5.sqlite", tmp_path / "compat.sqlite"]
    _ledger(paths[0], 0.1)
    _ledger(paths[1], 0.011, "unknown")
    _ledger(paths[2], 0.02)
    specs = [{"index": i, "fault_id": "fault"} for i in range(20)]
    (source / "manifest.json").write_text(json.dumps({"incidents": specs}))
    liquid = tmp_path / "liquid"
    _liquid_fixture(liquid, source, specs)
    result = pilot.budget_evidence(source, paths, liquid)
    assert result["prior_total_usd"] == pytest.approx(0.134)
    assert result["prior_ledgers"][1]["requests"][0]["state"] == "unknown"
    assert result["pilot_cap_usd"] == 0.15
    second_m5 = tmp_path / "m5-second.sqlite"
    _ledger(second_m5, 0.25)
    all_attempts = [paths[0], paths[1], second_m5, paths[2]]
    assert pilot.budget_evidence(source, all_attempts, liquid)["prior_total_usd"] == pytest.approx(0.384)
    with sqlite3.connect(second_m5) as db:
        db.execute("UPDATE requests SET charge=1.8")
    with pytest.raises(ValueError, match="exceed"):
        pilot.budget_evidence(source, all_attempts, liquid)
    with sqlite3.connect(paths[1]) as db:
        db.execute("UPDATE requests SET state='reserved'")
    with pytest.raises(ValueError, match="pending"):
        pilot.budget_evidence(source, paths, liquid)
    with sqlite3.connect(paths[1]) as db:
        db.execute("UPDATE requests SET state='unknown', charge=0.001")
    with pytest.raises(ValueError, match="insufficient unknown reservation"):
        pilot.budget_evidence(source, paths, liquid)
    with sqlite3.connect(paths[1]) as db:
        db.execute("UPDATE requests SET state='unknown', charge=1.8")
    with pytest.raises(ValueError, match="exceed"):
        pilot.budget_evidence(source, paths, liquid)
    with sqlite3.connect(paths[1]) as db:
        db.execute("UPDATE requests SET charge=0.011")
        db.execute("INSERT INTO campaign_stop VALUES (1, 'provider HTTP 402')")
    with pytest.raises(ValueError, match="active campaign stop"):
        pilot.budget_evidence(source, paths, liquid)


def test_pilot_profile_differs_only_by_reserve(pilot):
    first, second = pilot.conditions()
    assert first["reserve_final_seconds"] == 0 and second["reserve_final_seconds"] == 60
    assert {k: v for k, v in first.items() if k not in {"id", "reserve_final_seconds"}} == {
        k: v for k, v in second.items() if k not in {"id", "reserve_final_seconds"}
    }
    assert first["model"] == "xiaomi/mimo-v2.6-flash"


def test_offline_pilot_preflight_preserves_specs_and_budget(tmp_path, monkeypatch, pilot):
    from pagerbench import campaign

    source = tmp_path / "reference"
    (source / "provenance").mkdir(parents=True)
    indices = [0, 4, *range(5, 23)]
    specs = [
        {
            "index": i,
            "fault_id": "queue-poison-message" if i == 0 else "notifications-timeout-config",
            "seed": i,
            "load": {"name": "low", "rate": 12},
            "inject_offset_s": 20.0,
            "noise": [],
        }
        for i in indices
    ]
    selection_bytes = json.dumps({"selected_specs": specs}).encode()
    (source / "provenance" / "selection.json").write_bytes(selection_bytes)
    endpoints = [
        {
            "provider_name": provider,
            "pricing": {
                "prompt": "0.00000014",
                "completion": "0.00000028",
                "input_cache_read": "0.0000000028",
            },
        }
        for provider in ("Darkbloom", "Xiaomi", "DeepInfra")
    ]
    price_bytes = json.dumps(
        {"models": {pilot.PROFILE["model"]: {"response": {"data": {"endpoints": endpoints}}}}}
    ).encode()
    (source / "provenance" / "provider_prices.json").write_bytes(price_bytes)
    args = {
        "faults": campaign.PORTABLE_FAULTS,
        "reps": 5,
        "seed": 5,
        "hold_s": 20,
        "detect_timeout_s": 360,
        "matched_selection": {
            "selection_sha256": pilot.digest(selection_bytes),
            "provider_prices_sha256": pilot.digest(price_bytes),
        },
    }
    profiles = campaign._condition_configs(30, 120, 2, [{**pilot.PROFILE, "id": "mimo-tool_agent"}])
    (source / "manifest.json").write_text(json.dumps({"args": args, "incidents": specs}))
    (source / "campaign.json").write_text(json.dumps({"args": args, "conditions": profiles}))
    rows = [
        {
            "index": s["index"],
            "fault_id": s["fault_id"],
            "seed": s["seed"],
            "status": "detected",
            "config": {"id": f"mimo-{strategy}"},
        }
        for s in specs
        for strategy in ("tool_agent", "single_prompt", "no_runbooks")
    ]
    (source / "scorecard.json").write_text(json.dumps({"abort_reason": None, "incidents": rows}))
    for spec in specs[:2]:
        d = source / "physics" / "incidents" / f"{spec['index']:03d}-{spec['fault_id']}"
        d.mkdir(parents=True)
        (d / "spec.json").write_text(json.dumps(spec))
        (d / "result.json").write_text('{"status": "detected"}')
    ledgers = [source / "budget.sqlite", tmp_path / "m5.sqlite", tmp_path / "compat.sqlite"]
    for path in ledgers:
        _ledger(path, 0.01)
    liquid = tmp_path / "liquid"
    _liquid_fixture(liquid, source, specs)
    monkeypatch.setattr(pilot, "candidate_identity", lambda: {"git_head": "test", "git_dirty": False})
    selected = tmp_path / "plan.json"
    pilot.prepare(source, selected, ledgers, liquid)
    seen = {}

    def fake_run(*args, **kwargs):
        seen.update(kwargs)
        return {"abort_reason": None}

    monkeypatch.setattr(pilot.campaign, "run_campaign", fake_run)
    pilot.execute(source, selected, tmp_path / "pilot", ledgers, liquid)
    assert [s.index for s in seen["planned_specs"]] == [0, 4]
    assert seen["budget_usd"] == 0.15
    assert [c["reserve_final_seconds"] for c in seen["conditions_override"]] == [0, 60]
    assert seen["selection_files"]["selection.json"] == selected.read_bytes()
    monkeypatch.setattr(pilot, "candidate_identity", lambda: {"git_head": "changed", "git_dirty": False})
    with pytest.raises(ValueError, match="candidate implementation changed"):
        pilot.execute(source, selected, tmp_path / "pilot", ledgers, liquid)
    monkeypatch.setattr(pilot, "candidate_identity", lambda: {"git_head": "test", "git_dirty": False})
    with sqlite3.connect(ledgers[1]) as db:
        db.execute("UPDATE requests SET charge=0.02")
    with pytest.raises(ValueError, match="budget evidence changed"):
        pilot.execute(source, selected, tmp_path / "pilot", ledgers, liquid)

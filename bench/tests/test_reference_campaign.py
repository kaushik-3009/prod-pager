import importlib.util
import json
from pathlib import Path

import pytest


@pytest.fixture
def module():
    path = Path(__file__).resolve().parents[2] / "scripts" / "run_reference_campaign.py"
    spec = importlib.util.spec_from_file_location("reference_campaign", path)
    assert spec and spec.loader
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def test_plan_and_safe_handoff(tmp_path, monkeypatch, module):
    from pagerbench import campaign

    source = tmp_path / "source"
    source.mkdir()
    faults = campaign.PORTABLE_FAULTS
    specs = [
        {
            "index": i,
            "fault_id": faults[i % 20],
            "seed": i,
            "load": {"name": ("low", "medium", "high")[i % 3], "rate": (12, 20, 28)[i % 3]},
            "inject_offset_s": 20.0,
            "noise": [],
        }
        for i in range(77)
    ]
    args = {"faults": faults, "reps": 5, "seed": 1, "hold_s": 20, "detect_timeout_s": 360}
    (source / "manifest.json").write_text(json.dumps({"args": args, "incidents": specs}))
    (source / "campaign.json").write_text(json.dumps({"conditions": campaign._condition_configs(30, 120, 2)}))
    rows = [
        {
            "index": s["index"],
            "fault_id": s["fault_id"],
            "seed": s["seed"],
            "config": {"id": f"glm-{strategy}"},
        }
        for s in specs
        for strategy in ("tool_agent", "single_prompt", "no_runbooks")
    ]
    (source / "scorecard.json").write_text(json.dumps({"incidents": rows}))
    selection_path = tmp_path / "selection.json"
    selection = module.prepare(source, selection_path)
    assert len(selection["selected_indices"]) == 20
    assert len(selection["balance"]["selected_faults"]) == 20
    # Perturbing source results and model outcomes cannot select different specs.
    selected_again, _ = module.select_specs(json.loads((source / "manifest.json").read_text()))
    assert selected_again == selection["selected_specs"]
    for s in selected_again:
        d = source / "physics" / "incidents" / f"{s['index']:03d}-{s['fault_id']}"
        d.mkdir(parents=True)
        (d / "spec.json").write_text(json.dumps(s))
        (d / "result.json").write_text('{"injected_at": 123}')
    endpoints = [
        {
            "provider_name": p,
            "pricing": {
                "prompt": "0.00000014",
                "completion": "0.00000028",
                "input_cache_read": "0.0000000028",
            },
        }
        for p in ("Darkbloom", "Xiaomi", "DeepInfra")
    ]
    price = tmp_path / "prices.json"
    price.write_text(
        json.dumps({"models": {"xiaomi/mimo-v2.6-flash": {"response": {"data": {"endpoints": endpoints}}}}})
    )
    seen = {}

    def fake_run(*args, conditions_override, **kwargs):
        seen.update(kwargs)
        assert all(c["model"] == "xiaomi/mimo-v2.6-flash" for c in conditions_override)
        return {"abort_reason": None}

    monkeypatch.setattr(module.campaign, "run_campaign", fake_run)
    out = tmp_path / "reference"
    module.execute(source, selection_path, price, out)
    assert seen["budget_usd"] == 1.5 and len(seen["planned_specs"]) == 20
    assert seen["selection_files"]["selection.json"] == selection_path.read_bytes()
    assert seen["selection_files"]["provider_prices.json"] == price.read_bytes()
    original_configs = campaign._condition_configs

    def drifted_configs(*args, **kwargs):
        result = original_configs(*args, **kwargs)
        result[0]["prompt_sha256"] = "changed"
        return result

    monkeypatch.setattr(campaign, "_condition_configs", drifted_configs)
    with pytest.raises(ValueError, match="comparison hash drift"):
        module.execute(source, selection_path, price, out)
    monkeypatch.setattr(campaign, "_condition_configs", original_configs)
    endpoints[0]["pricing"]["prompt"] = "0.000001"
    price.write_text(
        json.dumps({"models": {"xiaomi/mimo-v2.6-flash": {"response": {"data": {"endpoints": endpoints}}}}})
    )
    with pytest.raises(ValueError, match="price exceeds"):
        module.execute(source, selection_path, price, out)
    with pytest.raises(FileExistsError):
        module.prepare(source, selection_path)

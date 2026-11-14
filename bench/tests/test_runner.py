import json
from types import SimpleNamespace

from pagerbench import runner


def test_failed_load_generator_is_recorded_without_injecting(monkeypatch, tmp_path):
    spec = runner.plan(["flag-new-pricing"], 1, 41)[0]

    class DeadLoad:
        stopped = False

        def __init__(self, profile, log_path):
            pass

        def alive(self):
            return False

        def stop(self):
            type(self).stopped = True

    monkeypatch.setattr(runner.stack, "reset", lambda **kwargs: None)
    monkeypatch.setattr(runner.stack, "Load", DeadLoad)
    monkeypatch.setattr(runner.time, "sleep", lambda _: None)
    monkeypatch.setattr(
        runner.stack,
        "health_gate",
        lambda: (_ for _ in ()).throw(AssertionError("health gate must not run")),
    )
    original_fault = runner.BY_ID[spec.fault_id]
    sentinel_fault = SimpleNamespace(
        id=spec.fault_id,
        truth=original_fault.truth,
        inject=lambda _: (_ for _ in ()).throw(AssertionError("fault must not be injected")),
    )
    monkeypatch.setattr(runner, "BY_ID", {**runner.BY_ID, spec.fault_id: sentinel_fault})

    result = runner.run_incident(
        spec,
        tmp_path,
        hold_s=0,
        detect_timeout_s=1,
        log=lambda _: None,
    )

    result_path = tmp_path / "incidents" / "000-flag-new-pricing" / "result.json"
    assert result.status == "error"
    assert "load generator exited during warm-up" in result.error
    assert DeadLoad.stopped
    assert result_path.is_file()
    assert json.loads(result_path.read_text())["status"] == "error"

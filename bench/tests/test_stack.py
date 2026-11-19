"""Health gate: the observability backends must be ready and stable (no Docker needed)."""

from pagerbench import stack


def test_backend_reason_flags_a_restart_then_recovers(monkeypatch):
    counts = {"prometheus": 0, "loki": 0, "tempo": 0}
    monkeypatch.setattr(stack, "backend_restarts", lambda: dict(counts))
    monkeypatch.setattr(stack, "_ready", lambda url: True)
    baseline = stack.backend_restarts()
    assert stack._backend_reason(baseline) == ""
    counts["tempo"] = 1
    assert stack._backend_reason(baseline) == "backend restarted: tempo"
    assert stack._backend_reason(baseline) == ""  # stable again from the new count


def test_backend_reason_flags_an_unready_backend(monkeypatch):
    monkeypatch.setattr(stack, "backend_restarts", lambda: {"prometheus": 0, "loki": 0, "tempo": 0})
    monkeypatch.setattr(stack, "_ready", lambda url: "3200" not in url)
    assert stack._backend_reason({"prometheus": 0, "loki": 0, "tempo": 0}) == "backend not ready: tempo"


def test_gate_fails_while_a_backend_crash_loops(monkeypatch):
    clock = {"t": 0.0}
    loops = {"n": 0}

    def restarts():
        loops["n"] += 1
        return {"prometheus": 0, "loki": 0, "tempo": loops["n"]}  # a new restart every poll

    monkeypatch.setattr(stack.time, "monotonic", lambda: clock["t"])
    monkeypatch.setattr(stack.time, "sleep", lambda s: clock.update(t=clock["t"] + s))
    monkeypatch.setattr(stack, "backend_restarts", restarts)
    monkeypatch.setattr(stack, "_ready", lambda url: True)
    monkeypatch.setattr(stack, "_unhealthy_reason", lambda: "")
    gate = stack.health_gate(stable_s=30, timeout_s=150)
    assert not gate.ok and gate.reason == "backend restarted: tempo"


def test_gate_passes_when_backends_are_stable(monkeypatch):
    clock = {"t": 0.0}
    monkeypatch.setattr(stack.time, "monotonic", lambda: clock["t"])
    monkeypatch.setattr(stack.time, "sleep", lambda s: clock.update(t=clock["t"] + s))
    monkeypatch.setattr(stack, "backend_restarts", lambda: {"prometheus": 0, "loki": 0, "tempo": 2})
    monkeypatch.setattr(stack, "_ready", lambda url: True)
    monkeypatch.setattr(stack, "_unhealthy_reason", lambda: "")
    gate = stack.health_gate(stable_s=30, timeout_s=150)
    assert gate.ok and gate.waited_s >= 30


def test_timed_out_gate_names_the_last_problem(monkeypatch):
    clock = {"t": 0.0}
    monkeypatch.setattr(stack.time, "monotonic", lambda: clock["t"])
    monkeypatch.setattr(stack.time, "sleep", lambda s: clock.update(t=clock["t"] + s))
    monkeypatch.setattr(stack, "backend_restarts", lambda: {"prometheus": 0, "loki": 0, "tempo": 0})
    monkeypatch.setattr(stack, "_ready", lambda url: clock["t"] > 130)  # ready only near the end
    monkeypatch.setattr(stack, "_unhealthy_reason", lambda: "")
    gate = stack.health_gate(stable_s=30, timeout_s=150)
    assert not gate.ok and "last problem: backend not ready" in gate.reason

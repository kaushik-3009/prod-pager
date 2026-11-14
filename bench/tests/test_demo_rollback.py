"""Offline safety checks for the M5 demonstration entry point."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path
from typing import Any

import pytest

from pagerbench.campaign import BudgetLedger


def load_demo(monkeypatch: pytest.MonkeyPatch) -> Any:
    scripts = Path(__file__).resolve().parents[2] / "scripts"
    monkeypatch.syspath_prepend(str(scripts))
    spec = importlib.util.spec_from_file_location("demo_rollback_test", scripts / "demo_rollback.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_worker_uses_inherited_or_exclusive_lab_lock(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    demo = load_demo(monkeypatch)
    monkeypatch.setattr(demo, "lab_lock_path", lambda: tmp_path / "lab.lock")
    with demo.lab_lock() as parent_fd:
        inherited_fd = os.dup(parent_fd)
        try:
            demo.verify_lock(inherited_fd)
            with pytest.raises(RuntimeError, match="holds the pager lab lock"), demo.lab_lock():
                pytest.fail("standalone worker acquired another process's lab lock")
            unrelated = os.open(tmp_path / "unrelated", os.O_CREAT | os.O_RDWR, 0o600)
            try:
                with pytest.raises(RuntimeError, match="invalid inherited"):
                    demo.verify_lock(unrelated)
            finally:
                os.close(unrelated)
        finally:
            os.close(inherited_fd)
    with demo.lab_lock():
        pass


def test_budget_wrapper_retains_unknown_and_stops_on_402(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    demo = load_demo(monkeypatch)

    class ProviderError(Exception):
        status_code = 402

    class FakeModel:
        name = "model"
        effort = "medium"
        max_tokens = 4096

        def __init__(self, exc: Exception) -> None:
            self.exc = exc
            self.calls = 0

        def create(self, *args: Any) -> dict[str, Any]:
            self.calls += 1
            raise self.exc

    ledger = BudgetLedger(tmp_path / "budget.sqlite", 0.2)
    try:
        timeout = FakeModel(TimeoutError())
        with pytest.raises(TimeoutError):
            demo.GuardedModel(timeout, ledger, 0.011, ("morph",)).create("", [], [])
        payment = FakeModel(ProviderError())
        guarded = demo.GuardedModel(payment, ledger, 0.011, ("morph",))
        with pytest.raises(ProviderError):
            guarded.create("", [], [])
        with pytest.raises(RuntimeError, match="402"):
            guarded.create("", [], [])
        assert payment.calls == 1
        assert ledger.db.execute("SELECT state,charge FROM requests ORDER BY id").fetchall() == [
            ("unknown", 0.011),
            ("unknown", 0.011),
        ]
        assert ledger.stop_reason() == "provider HTTP 402"
    finally:
        ledger.close()


def test_invalid_price_is_rejected_before_lab_or_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    demo = load_demo(monkeypatch)
    snapshot = tmp_path / "prices.json"
    endpoints = [
        {
            "provider_name": provider,
            "pricing": {"prompt": "0.000001", "completion": "0", "input_cache_read": "0"},
        }
        for provider in ("morph", "relace", "darkbloom")
    ]
    snapshot.write_text(
        json.dumps({"models": {"z-ai/glm-5.3-flash": {"response": {"data": {"endpoints": endpoints}}}}})
    )
    out = tmp_path / "must-not-exist"
    monkeypatch.setattr(
        sys,
        "argv",
        ["demo_rollback.py", "--automated-demo", "--out", str(out), "--price-snapshot", str(snapshot)],
    )
    monkeypatch.setattr(demo, "lab_lock", lambda: pytest.fail("lab lock touched before validating price"))
    with pytest.raises(ValueError, match="price exceeds approved bound"):
        demo.main()
    assert not out.exists()


def test_demo_budget_allows_thirty_reserved_calls_and_rejects_larger_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextlib import contextmanager

    from pageragent import graph, openrouter
    from pageragent.llm import ScriptedModel

    demo = load_demo(monkeypatch)
    snapshot = tmp_path / "prices.json"
    snapshot.write_text("{}")
    monkeypatch.setattr(demo, "validate_prices", lambda *args: b"{}")
    monkeypatch.setattr(openrouter, "OpenRouterModel", lambda *args, **kwargs: object())

    @contextmanager
    def fake_lock():
        yield 1

    captured = {}
    monkeypatch.setattr(demo, "lab_lock", fake_lock)
    monkeypatch.setattr(
        demo,
        "run_demo",
        lambda args, budget, *rest: (
            captured.update(ledger=args.total_cost_cap, budget=budget, allow=args.allow_budget_exhausted) or 0
        ),
    )
    base = [
        "demo_rollback.py",
        "--automated-demo",
        "--out",
        str(tmp_path / "unused"),
        "--price-snapshot",
        str(snapshot),
    ]
    monkeypatch.setattr(sys, "argv", [*base, "--total-cost-cap", "0.33"])
    assert demo.main() == 0
    assert captured["ledger"] == 0.33 and captured["budget"].max_cost_usd == 0.33
    assert captured["budget"].max_request_bytes == 98304
    assert captured["budget"].reserve_final_seconds == 0 and captured["allow"] is False
    monkeypatch.setattr(sys, "argv", [*base, "--reserve-final-seconds", "60", "--allow-budget-exhausted"])
    assert demo.main() == 0
    assert captured["budget"].reserve_final_seconds == 60 and captured["allow"] is True
    for value in ("-1", "120", "nan", "inf"):
        monkeypatch.setattr(sys, "argv", [*base, "--reserve-final-seconds", value])
        with pytest.raises(SystemExit):
            demo.main()
    inv = graph.Investigator(ScriptedModel([]), [], "", budget=captured["budget"])
    usage = graph.initial_state("incident", "test")["usage"]
    usage["llm_calls"] = 29
    assert inv._over_budget(usage) is None
    usage["llm_calls"] = 30
    assert inv._over_budget(usage) == "llm_calls 30 >= 30"
    monkeypatch.setattr(sys, "argv", [*base, "--total-cost-cap", "0.34"])
    with pytest.raises(SystemExit):
        demo.main()


def test_96k_envelope_price_bound_and_oversize_rejection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    demo = load_demo(monkeypatch)
    snapshot = tmp_path / "prices.json"
    endpoints = [
        {
            "provider_name": provider,
            "pricing": {
                "prompt": "0.000000099",
                "completion": "0.00000018",
                "input_cache_read": "0.000000042",
            },
        }
        for provider in ("morph", "relace", "darkbloom")
    ]
    snapshot.write_text(
        json.dumps({"models": {"z-ai/glm-5.3-flash": {"response": {"data": {"endpoints": endpoints}}}}})
    )
    assert demo.validate_prices(snapshot, ("morph", "relace", "darkbloom"), 0.011, 98304)
    with pytest.raises(ValueError, match="insufficient"):
        demo.validate_prices(snapshot, ("morph",), 0.0104, 98304)
    out = tmp_path / "must-not-exist"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "demo_rollback.py",
            "--automated-demo",
            "--out",
            str(out),
            "--price-snapshot",
            str(snapshot),
            "--max-request-bytes",
            "98305",
        ],
    )
    monkeypatch.setattr(demo, "lab_lock", lambda: pytest.fail("lab lock touched"))
    with pytest.raises(SystemExit):
        demo.main()
    assert not out.exists()

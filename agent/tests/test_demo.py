"""`pager demo`: the fictional shop answers like the real stores, and the recorded run replays to a report."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pageragent import cli, demo
from pageragent.registry import build_tools_for


@pytest.fixture
def shop():  # type: ignore[no-untyped-def]
    httpd, base = demo.start_shop()
    yield base
    httpd.shutdown()


def test_the_shop_shows_the_incident_and_the_decoy(shop: str) -> None:
    tools = {t.name: t for t in build_tools_for(demo.demo_config(shop))}
    assert set(tools) == {
        "alerts_active",
        "metrics_list",
        "promql_instant",
        "promql_range",
        "logs_search",
        "code_changes",
    }
    ratio = tools["promql_instant"](query="service:http_error_ratio:rate5m").text
    assert '{service="orders"} = 0.33' in ratio and '{service="payments"} = 0.002' in ratio
    rng = tools["promql_range"](query='service:http_error_ratio:rate5m{service="orders"}', minutes=30).text
    assert "0.001->0.33" in rng
    assert tools["promql_instant"](query="nonexistent_metric").text == "no series"
    logs = tools["logs_search"](service="orders", level="ERROR").text
    assert "division by zero" in logs
    assert (
        "client timeout 2s -> 3s"
        in tools["logs_search"](service="payments", minutes=60, contains="timeout").text
    )
    orders = tools["code_changes"](service="orders", hours=2).text
    assert "Refactor bulk discount calculation (#412)" in orders and "services/orders/pricing.go" in orders
    assert "raise client timeout" in tools["code_changes"](service="payments", hours=2).text


def test_the_recorded_run_replays_to_a_complete_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    lines: list[str] = []
    assert demo.run(tmp_path, log=lines.append) == 0
    text = "\n".join(lines)
    assert text.startswith("Replaying a recorded run of z-ai/glm-5.3-flash")
    assert "# Pager demo-" in text and "orders / code_regression" in text
    assert "no model cost" in text
    [run] = list(tmp_path.glob("demo-*/run.json"))
    assert json.loads(run.read_text())["status"] == "complete"


def test_cli_version_and_demo_config_errors(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as e:
        cli.main(["--version"])
    assert e.value.code == 0 and capsys.readouterr().out.startswith("pager ")
    cfg = tmp_path / "p.toml"
    cfg.write_text('[system]\nname = "x"\n')
    assert cli.main(["demo", "--config", str(cfg), "--out", str(tmp_path)]) == 2
    assert "has no [model] section" in capsys.readouterr().err

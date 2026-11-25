"""pager.toml, alert intake, notifications and the `pager` CLI (no network, no model)."""

from __future__ import annotations

import json
import threading
import urllib.request
from pathlib import Path
from typing import Any

import httpx
import pytest

from pageragent import alerts, cli, notify, prompts, service
from pageragent.config import ConfigError, Notify, lab_config, load, parse
from pageragent.openrouter import OpenAICompatModel
from pageragent.registry import build_tools, build_tools_for

AM_PAYLOAD = {
    "version": "4",
    "status": "firing",
    "alerts": [
        {
            "status": "firing",
            "labels": {"alertname": "HighErrorRate", "service": "checkout", "severity": "critical"},
            "annotations": {"summary": "5xx above 5%"},
            "startsAt": "2026-11-18T10:00:00Z",
        },
        {"status": "resolved", "labels": {"alertname": "Old"}, "annotations": {}},
    ],
}
GRAFANA_PAYLOAD = {  # Grafana Alerting webhook: Alertmanager-shaped alerts plus extra fields
    "receiver": "pager",
    "status": "firing",
    "orgId": 1,
    "title": "[FIRING:1] HighLatency",
    "alerts": [
        {
            "status": "firing",
            "labels": {"alertname": "HighLatency", "service": "api", "grafana_folder": "prod"},
            "annotations": {"summary": "p99 > 1s"},
            "startsAt": "2026-11-18T10:00:00Z",
            "values": {"B": 1.4},
            "dashboardURL": "http://grafana/d/x",
        }
    ],
}


# ---- config -----------------------------------------------------------------------


def test_config_reads_secrets_only_from_named_env_vars(tmp_path: Path) -> None:
    path = tmp_path / "pager.toml"
    path.write_text(
        """
[system]
name = "acme"
[sources.prometheus]
url = "http://prom:9090"
[sources.postgres]
dsn_env = "PG_DSN"
[model]
backend = "openai"
name = "llama3.1"
base_url = "http://localhost:11434/v1"
[[notify]]
type = "slack"
url_env = "HOOK"
"""
    )
    cfg = load(path, env={"PG_DSN": "postgresql://ro@db/x", "HOOK": "https://hooks.example/abc"})
    assert cfg.sources.postgres_dsn == "postgresql://ro@db/x"
    assert cfg.notify == (Notify("slack", url="https://hooks.example/abc"),)
    assert not cfg.lab
    with pytest.raises(ConfigError, match="PG_DSN"):
        load(path, env={"HOOK": "https://hooks.example/abc"})


@pytest.mark.parametrize(
    "raw, message",
    [
        ({"sources": {"prometheus": {"url": "prom:9090"}}}, "http"),
        ({"sources": {"loki": {"url": "http://l", "service_label": 'x"} or {a="'}}}, "label name"),
        ({"model": {"backend": "openai"}}, "base_url"),
        ({"model": {"backend": "magic"}}, "backend"),
        ({"notify": [{"type": "pager"}]}, "type"),
        ({"surprise": {}}, "unknown"),
    ],
)
def test_config_rejects_bad_values(raw: dict[str, Any], message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        parse(raw, env={})


def test_tools_follow_configured_sources_and_lab_is_unchanged() -> None:
    assert [t.name for t in build_tools_for(lab_config())] == [t.name for t in build_tools()]
    assert prompts.system_prompt(lab_config()) == prompts.SYSTEM
    cfg = parse({"sources": {"tempo": {"url": "http://t:3200"}, "runbooks": {"dir": "runbooks"}}}, env={})
    assert sorted(t.name for t in build_tools_for(cfg)) == [
        "runbook_read",
        "runbook_search",
        "trace_get",
        "traces_search",
    ]
    text = prompts.system_prompt(cfg)
    assert "traces (Tempo)" in text and "e-commerce" not in text


# ---- alerts -----------------------------------------------------------------------


@pytest.mark.parametrize("payload", [AM_PAYLOAD, GRAFANA_PAYLOAD])
def test_webhooks_yield_firing_alerts_only(payload: dict[str, Any]) -> None:
    firing = alerts.from_webhook(payload)
    assert len(firing) == 1 and firing[0]["status"] == "firing"
    assert set(firing[0]) == {"status", "labels", "annotations", "startsAt"}


def test_bad_payloads_are_rejected_and_values_capped() -> None:
    for bad in ({"no": "alerts"}, {"alerts": [1]}, {"alerts": [{"labels": {}}]}):
        with pytest.raises(alerts.AlertError):
            alerts.from_webhook(bad)
    big = {"alerts": [{"labels": {"alertname": "A", "x": "y" * 5000}}]}
    assert len(alerts.from_webhook(big)[0]["labels"]["x"]) == alerts.MAX_VALUE_CHARS


def test_group_key_ignores_order_and_extra_labels() -> None:
    a = alerts.from_webhook(AM_PAYLOAD)
    b = [{**a[0], "labels": {**a[0]["labels"], "pod": "x-1"}}]
    assert alerts.group_key(a) == alerts.group_key(b)


# ---- notify -----------------------------------------------------------------------

REPORT = {
    "summary": "checkout errors after deploy",
    "root_cause": {"service": "checkout", "mechanism": "code_regression", "explanation": "bad build"},
    "confidence": 0.8,
    "remediation": {
        "action_type": "rollback",
        "target": "checkout",
        "params": {},
        "rationale": "deploy at onset",
        "evidence_refs": ["E2"],
    },
    "hypotheses": [
        {
            "service": "checkout",
            "mechanism": "code_regression",
            "statement": "s",
            "evidence_for": ["E2"],
            "evidence_against": [],
            "status": "confirmed",
        }
    ],
    "timeline": [],
    "unknowns": ["traces unavailable"],
    "postmortem_md": "# PM",
}


def test_deliver_writes_file_and_posts_without_leaking_urls(tmp_path: Path) -> None:
    seen: list[tuple[str, Any]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append((str(req.url), json.loads(req.content)))
        return httpx.Response(200)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    targets = (
        Notify("file", dir=str(tmp_path)),
        Notify("slack", url="https://hooks.example/secret-1"),
        Notify("webhook", url="https://hooks.example/secret-2"),
    )
    firing = alerts.from_webhook(AM_PAYLOAD)
    out = notify.deliver(
        targets, incident_id="i1", status="complete", report=REPORT, alerts=firing, http=client
    )
    assert [r["ok"] for r in out] == [True, True, True]
    assert "secret" not in json.dumps(out)
    md = (tmp_path / "i1.md").read_text()
    assert "checkout" in md and "needs human approval" in md and "traces unavailable" in md
    slack, hook = seen[0][1], seen[1][1]
    assert set(slack) == {"text"} and "rollback checkout" in slack["text"]
    assert hook["report"]["confidence"] == 0.8 and hook["incident_id"] == "i1"


def test_delivery_failure_is_reported_not_raised() -> None:
    def boom(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    out = notify.deliver(
        (Notify("webhook", url="https://down.example/x"),),
        incident_id="i",
        status="failed",
        report=None,
        alerts=[],
        http=httpx.Client(transport=httpx.MockTransport(boom)),
    )
    assert out == [{"type": "webhook", "ok": False, "detail": "ConnectError"}]


# ---- intake and server ------------------------------------------------------------


def test_intake_cooldown_dedupes_a_repeating_group() -> None:
    now = [0.0]
    intake = service.Intake(cooldown_s=600, clock=lambda: now[0])
    firing = alerts.from_webhook(AM_PAYLOAD)
    assert intake.offer(firing) == "queued"
    assert intake.offer(firing) == "duplicate"
    now[0] = 601
    assert intake.offer(firing) == "queued"
    assert intake.offer([]) == "empty"


def test_http_handler_accepts_webhooks_and_serves_reports(tmp_path: Path) -> None:
    from http.server import ThreadingHTTPServer

    intake = service.Intake(cooldown_s=600)
    (tmp_path / "20261118-abc").mkdir()
    (tmp_path / "20261118-abc" / "report.md").write_text("# hello")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), service.make_handler(intake, tmp_path))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:

        def post(path: str, body: Any) -> tuple[int, dict[str, Any]]:
            req = urllib.request.Request(base + path, data=json.dumps(body).encode(), method="POST")
            try:
                with urllib.request.urlopen(req) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read())

        assert post("/alerts", AM_PAYLOAD) == (202, {"result": "queued", "alerts": 1})
        assert post("/alerts/grafana", GRAFANA_PAYLOAD)[1]["result"] == "queued"
        assert post("/alerts", AM_PAYLOAD)[1]["result"] == "duplicate"
        assert post("/alerts", {"nope": 1})[0] == 400
        assert post("/other", AM_PAYLOAD)[0] == 404
        with urllib.request.urlopen(base + "/reports/20261118-abc") as r:
            assert r.read() == b"# hello"
        with urllib.request.urlopen(base + "/healthz") as r:
            assert json.loads(r.read())["queued"] == 2
    finally:
        httpd.shutdown()


# ---- end to end with a scripted model ---------------------------------------------


def test_pager_investigate_end_to_end_with_scripted_model(tmp_path: Path) -> None:
    (tmp_path / "runbooks").mkdir()
    (tmp_path / "runbooks" / "HighErrorRate.md").write_text(
        "# HighErrorRate\nRoll back the last checkout deploy."
    )
    cfg_path = tmp_path / "pager.toml"
    cfg_path.write_text(
        f"""
[system]
name = "acme checkout"
[sources.runbooks]
dir = "{tmp_path / "runbooks"}"
[[notify]]
type = "file"
dir = "{tmp_path / "out"}"
"""
    )
    alert_path = tmp_path / "alert.json"
    alert_path.write_text(json.dumps(AM_PAYLOAD))
    report = {**REPORT, "hypotheses": [{**REPORT["hypotheses"][0], "evidence_for": ["E1"]}]}
    report["remediation"] = {**REPORT["remediation"], "evidence_refs": ["E1"]}
    script = tmp_path / "script.jsonl"
    responses = [
        {
            "content": [
                {
                    "type": "tool_use",
                    "id": "t1",
                    "name": "runbook_search",
                    "input": {"query": "HighErrorRate"},
                }
            ],
            "stop_reason": "tool_use",
            "usage": {"input_tokens": 10, "output_tokens": 5},
        },
        {
            "content": [{"type": "tool_use", "id": "t2", "name": "submit_report", "input": report}],
            "stop_reason": "tool_use",
            "usage": {"input_tokens": 10, "output_tokens": 5},
        },
    ]
    script.write_text("".join(json.dumps({"kind": "llm", "response": r}) + "\n" for r in responses))
    rc = cli.main(
        [
            "investigate",
            "--config",
            str(cfg_path),
            "--alert",
            str(alert_path),
            "--out",
            str(tmp_path / "reports"),
            "--replay",
            str(script),
        ]
    )
    assert rc == 0
    [incident] = list((tmp_path / "reports").iterdir())
    assert json.loads((incident / "report.json").read_text())["root_cause"]["service"] == "checkout"
    assert (incident / "report.md").is_file() and (incident / "alerts.json").is_file()
    assert list((tmp_path / "out").glob("*.md"))
    tools = [json.loads(line) for line in (incident / "transcript.jsonl").read_text().splitlines()]
    assert any(e.get("kind") == "tool" and e["name"] == "runbook_search" for e in tools)


def test_check_reports_missing_sources() -> None:
    results = service.check(parse({}, env={}))
    assert results == [("sources", False, "no sources configured; the agent would have no tools")]


# ---- OpenAI-compatible model ------------------------------------------------------


def test_openai_compatible_body_is_standard_and_keyless() -> None:
    sent: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        sent.append(req)
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "hi"}, "finish_reason": "stop"}]}
        )

    m = OpenAICompatModel(
        "llama3.1", "http://localhost:11434/v1/", http=httpx.Client(transport=httpx.MockTransport(handler))
    )
    out = m.create("sys", [{"role": "user", "content": "x"}], [])
    assert out["content"] == [{"type": "text", "text": "hi"}]
    body = json.loads(sent[0].content)
    assert str(sent[0].url) == "http://localhost:11434/v1/chat/completions"
    assert set(body) == {"model", "messages", "tools", "max_tokens"}
    assert "authorization" not in {k.lower() for k in sent[0].headers}


def test_model_timeout_is_configurable_for_slow_local_models() -> None:
    from pageragent.config import ConfigError, parse
    from pageragent.service import model_from_config

    base = {"backend": "openai", "name": "qwen2.5:3b", "base_url": "http://127.0.0.1:11434/v1"}
    default = model_from_config(parse({"model": base}, env={}))
    slow = model_from_config(parse({"model": {**base, "timeout_s": 900}}, env={}))
    assert default.http.timeout.read == 180.0  # type: ignore[attr-defined]
    assert slow.http.timeout.read == 900.0  # type: ignore[attr-defined]
    for bad in (5, 4000, "900", True):
        with pytest.raises(ConfigError, match="timeout_s"):
            parse({"model": {**base, "timeout_s": bad}}, env={})

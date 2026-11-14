"""Offline checks for the unified user-facing command."""

import json
from pathlib import Path
from types import SimpleNamespace

from pagercli import __main__ as cli


def test_report_json_reads_actual_report_without_writing(tmp_path, capsys):
    report = {
        "summary": "incident",
        "timeline": [],
        "hypotheses": [
            {
                "service": "orders",
                "mechanism": "feature_flag",
                "statement": "flag",
                "evidence_for": ["E1"],
                "status": "likely",
            }
        ],
        "root_cause": {"service": "orders", "mechanism": "feature_flag", "explanation": "flag"},
        "confidence": 0.5,
        "remediation": {
            "action_type": "set_flag",
            "target": "new_pricing=false",
            "rationale": "disable",
            "evidence_refs": ["E1"],
        },
        "postmortem_md": "incident",
    }
    path = tmp_path / "report.json"
    path.write_text(json.dumps(report))
    (tmp_path / "run.json").write_text(json.dumps({"status": "complete", "usage": {"cost_usd": 0.02}}))
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    assert cli.main(["report", str(tmp_path), "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["report"]["root_cause"]["service"] == "orders"
    assert result["run"]["usage"]["cost_usd"] == 0.02
    assert before == {p.name: p.read_bytes() for p in tmp_path.iterdir()}


def test_delegation_preserves_arguments_and_exit_code(monkeypatch):
    seen = []

    def run(command, *, check):
        seen.append(command)
        assert check is False
        return SimpleNamespace(returncode=7)

    monkeypatch.setattr(cli.subprocess, "run", run)
    assert cli.main(["investigate", "--help"]) == 7
    assert seen[0][1:] == [
        "-m",
        "pageragent",
        "investigate",
        "--backend",
        "openrouter",
        "--model",
        "z-ai/glm-5.3-flash",
        "--providers",
        "morph,relace,darkbloom",
        "--allow-provider-fallbacks",
        "--help",
    ]


def test_review_defaults_to_offline(monkeypatch, tmp_path, capsys):
    from pageragent import decision

    seen = []

    def run(agent_dir: Path, out: Path, *, live: bool, max_cost_usd: float) -> None:
        seen.append((agent_dir, out, live, max_cost_usd))

    monkeypatch.setattr(decision, "run", run)
    assert (
        cli.main(["review", "--agent-dir", str(tmp_path / "agent"), "--out", str(tmp_path / "out"), "--json"])
        == 0
    )
    assert seen[0][2] is False
    assert json.loads(capsys.readouterr().out)["status"] == "request_created"


def test_benchmark_requires_explicit_profile_and_execute(monkeypatch, capsys):
    def fail(*args, **kwargs):
        raise AssertionError("no command should run")

    monkeypatch.setattr(cli.subprocess, "run", fail)
    assert cli.main(["benchmark"]) == 0
    assert cli.main(["benchmark", "--profile", "legacy", "campaign"]) == 0
    assert "--execute" in capsys.readouterr().out


def test_explicit_investigation_backend_is_preserved(monkeypatch):
    seen = []
    monkeypatch.setattr(
        cli.subprocess, "run", lambda command, **kw: seen.append(command) or SimpleNamespace(returncode=0)
    )
    assert cli.main(["investigate", "--backend", "anthropic", "--help"]) == 0
    assert seen[0][1:] == ["-m", "pageragent", "investigate", "--backend", "anthropic", "--help"]


def test_model_factory_passes_provider_fallback(monkeypatch):
    from pageragent import llm, openrouter

    seen = {}

    def model(*args, **kwargs):
        seen.update(kwargs)
        return SimpleNamespace()

    monkeypatch.setattr(openrouter, "OpenRouterModel", model)
    llm.make_model("openrouter", providers=("morph", "relace", "darkbloom"), allow_provider_fallbacks=True)
    assert seen["providers"] == ("morph", "relace", "darkbloom")
    assert seen["allow_provider_fallbacks"] is True

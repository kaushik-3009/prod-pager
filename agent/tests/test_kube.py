"""Kubernetes tools against JSON captured from a real k3s cluster (fixtures/k8s), offline."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from pageragent.config import parse
from pageragent.registry import KUBERNETES_TOOLS, READ_ONLY_TOOLS, build_tools_for
from pageragent.tools import kube
from pageragent.tools.base import ToolError

FIX = Path(__file__).parent / "fixtures" / "k8s"
NOW = datetime(2026, 11, 19, 4, 3, 30, tzinfo=UTC)  # about 100 s after the faults were applied


def fake(log: list[list[str]] | None = None) -> kube.Kubectl:
    def run(argv: Any) -> str:
        argv = list(argv)
        if log is not None:
            log.append(argv)
        assert argv[:3] == ["kubectl", "--context", "test"] and argv[-1].startswith("--request-timeout=")
        verb, rest = argv[3], argv[4:]
        if verb == "logs":
            return "starting\nfatal: DATABASE_URL is not set\n"
        if rest[0] == "deployments" and rest[1] == "api":
            return (FIX / "deployment-api.json").read_text()
        if rest[0] == "applications.argoproj.io":
            raise ToolError('kubectl: error: the server doesn\'t have a resource type "applications"')
        return (FIX / f"{rest[0]}.json").read_text()

    return kube.guarded(["kubectl", "--context", "test"], run)


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(kube, "_now", lambda: NOW)


def tools() -> dict[str, Any]:
    return {t.name: t for t in kube.make_tools(fake(), argocd_namespace="argocd")}


def test_pods_put_problems_first_with_oom_and_pull_errors() -> None:
    text = tools()["k8s_pods"](namespace="shop").text
    first = text.splitlines()[1]
    assert first.startswith("! shop/")
    assert "last exit OOMKilled code 137" in text
    assert "ImagePullBackOff" in text and "CrashLoopBackOff" in text
    healthy = [ln for ln in text.splitlines() if ln.startswith("  shop/api-")]
    assert len(healthy) == 2 and text.index(healthy[0]) > text.index("OOMKilled")


def test_events_group_warnings_within_the_window() -> None:
    text = tools()["k8s_events"](namespace="shop", minutes=10).text
    assert text.startswith("Warning events in the last 10 min")
    assert "BackOff Pod/shop/oom-" in text and "x" in text


def test_events_outside_the_window_are_dropped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(kube, "_now", lambda: datetime(2026, 11, 20, tzinfo=UTC))  # a day later
    assert tools()["k8s_events"](namespace="shop", minutes=30).text == "no Warning events in the last 30 min"


def test_rollouts_show_the_bad_revision_and_the_deadline() -> None:
    text = tools()["k8s_rollouts"](namespace="shop").text
    api = text[text.index("shop/api") : text.index("shop/api") + 400]
    assert "ProgressDeadlineExceeded" in api
    assert "rev 2" in api and "nginx:9.99-does-not-exist" in api and "cause: v2 bump nginx" in api
    assert "rev 1" in api and "nginx:1.27-alpine" in api


def test_describe_hides_env_values_and_never_reads_secrets() -> None:
    log: list[list[str]] = []
    t = {x.name: x for x in kube.make_tools(fake(log))}
    text = t["k8s_describe"](kind="deployment", name="api", namespace="shop").text
    assert "env names (values hidden): MODE, DB_PASSWORD; from Secrets: DB_PASSWORD" in text
    assert "production" not in text  # the plain env value is hidden too
    assert not t["k8s_describe"](kind="secret", name="db", namespace="shop").ok
    assert all("secret" not in " ".join(a) for a in log)


def test_logs_and_missing_argocd() -> None:
    t = tools()
    logs = t["k8s_logs"](pod="crashy-6849b48b9b-hc25v", namespace="shop", previous=True).text
    assert "(previous container)" in logs and "DATABASE_URL" in logs
    assert t["argocd_apps"]().text.startswith("Argo CD is not installed")


def test_argocd_history_is_summarized() -> None:
    app = {
        "metadata": {"name": "checkout"},
        "status": {
            "sync": {"status": "Synced", "revision": "abc1234def"},
            "health": {"status": "Degraded", "message": "Deployment exceeded its progress deadline"},
            "operationState": {"phase": "Succeeded", "message": "successfully synced"},
            "history": [
                {
                    "revision": "0ld0ld0ld0",
                    "deployedAt": "2026-11-19T03:00:00Z",
                    "source": {"path": "k8s", "targetRevision": "main"},
                },
                {
                    "revision": "abc1234def",
                    "deployedAt": "2026-11-19T04:00:00Z",
                    "source": {"path": "k8s", "targetRevision": "main"},
                },
            ],
        },
    }
    out = kube.argocd_apps(lambda args: json.dumps({"items": [app]}), "argocd").text
    lines = out.splitlines()
    assert "checkout: sync Synced at abc1234def, health Degraded" in lines[1]
    assert lines[3].strip().startswith("deployed abc1234def 3m ago")  # newest first


@pytest.mark.parametrize(
    "args",
    [
        ["delete", "pod", "x"],
        ["apply", "-f", "x"],
        ["exec", "x", "--", "sh"],
        ["edit", "x"],
        ["auth", "reconcile"],
        [],
    ],
)
def test_guard_refuses_anything_but_reads(args: list[str]) -> None:
    ran: list[Any] = []
    call = kube.guarded(["kubectl"], lambda a: ran.append(a) or "")
    with pytest.raises(ToolError):
        call(args)
    assert ran == []


@pytest.mark.parametrize("bad", ["../x", "a b", "x;rm", "-n", "A" * 300])
def test_names_and_selectors_are_validated(bad: str) -> None:
    t = tools()
    assert not t["k8s_logs"](pod=bad).ok
    assert not t["k8s_pods"](namespace=bad).ok


def test_config_enables_kubernetes_tools_only_when_configured() -> None:
    assert KUBERNETES_TOOLS <= READ_ONLY_TOOLS
    none = parse({"sources": {"prometheus": {"url": "http://p:9090"}}}, env={})
    assert not {t.name for t in build_tools_for(none)} & KUBERNETES_TOOLS
    k8s = parse({"sources": {"kubernetes": {"context": "prod"}}}, env={})
    assert {t.name for t in build_tools_for(k8s)} == KUBERNETES_TOOLS - {"argocd_apps"}
    argo = parse({"sources": {"kubernetes": {"argocd_namespace": "argocd"}}}, env={})
    assert {t.name for t in build_tools_for(argo)} == KUBERNETES_TOOLS
    assert k8s.sources.kubernetes is not None and k8s.sources.kubernetes.base() == [
        "kubectl",
        "--context",
        "prod",
    ]

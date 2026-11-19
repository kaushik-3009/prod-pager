"""Read-only Kubernetes tools, through kubectl (DESIGN I1).

kubectl handles every way clusters authenticate (certificates, tokens, cloud
exec plugins). Two guards keep it read-only: `guarded` refuses any kubectl
verb other than get, logs and `auth can-i` before anything runs, and the
recommended role (deploy/kubernetes/pager-readonly.yaml) grants only get/list/watch
and no Secrets. Outputs are summaries: the model never sees Secret data or
environment variable values.
"""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from functools import partial
from typing import Any

from pageragent import summarize
from pageragent.tools.base import Tool, ToolError, ToolResult

READ_VERBS = frozenset({"get", "logs", "auth"})
KINDS = {  # kinds k8s_describe may read; Secrets and ConfigMaps are never offered
    "pod": "pods",
    "deployment": "deployments",
    "statefulset": "statefulsets",
    "daemonset": "daemonsets",
    "replicaset": "replicasets",
    "job": "jobs",
    "cronjob": "cronjobs",
    "service": "services",
    "node": "nodes",
    "hpa": "horizontalpodautoscalers",
}
NAME_RE = re.compile(r"^[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?$")
SELECTOR_RE = re.compile(r"^[A-Za-z0-9_./=!,-]{1,200}$")
POD_CAP, EVENT_CAP, DEPLOY_CAP, RS_PER_DEPLOY = 40, 30, 20, 4
MSG_CHARS = 200
TIMEOUT_S = 15

Kubectl = Callable[[Sequence[str]], str]


def guarded(base: Sequence[str], run: Callable[[Sequence[str]], str] | None = None) -> Kubectl:
    """A kubectl runner that only executes read verbs. `base` is ["kubectl", "--context", ...]."""

    def default(argv: Sequence[str]) -> str:
        try:
            p = subprocess.run(list(argv), capture_output=True, text=True, timeout=TIMEOUT_S, check=False)
        except FileNotFoundError as e:
            raise ToolError("kubectl not found on PATH") from e
        except subprocess.TimeoutExpired as e:
            raise ToolError(f"kubectl timed out after {TIMEOUT_S}s") from e
        if p.returncode != 0:
            raise ToolError(f"kubectl: {(p.stderr or p.stdout).strip()[:300]}")
        return p.stdout

    execute = run or default

    def call(args: Sequence[str]) -> str:
        if not args or args[0] not in READ_VERBS:
            raise ToolError(f"kubectl {args[0] if args else ''} is not allowed; only {sorted(READ_VERBS)}")
        if args[0] == "auth" and args[1:2] != ["can-i"]:
            raise ToolError("only `kubectl auth can-i` is allowed")
        return execute([*base, *args, f"--request-timeout={TIMEOUT_S}s"])

    return call


def _now() -> datetime:
    return datetime.now(UTC)


def _ns(namespace: str | None) -> list[str]:
    if namespace in (None, "", "all"):
        return ["--all-namespaces"]
    if not NAME_RE.match(namespace):
        raise ToolError(f"invalid namespace {namespace!r}")
    return ["--namespace", namespace]


def _items(raw: str) -> list[dict[str, Any]]:
    try:
        body = json.loads(raw)
    except ValueError as e:
        raise ToolError("kubectl returned non-JSON output") from e
    return list(body.get("items") or [])


def _age(ts: str | None, now: datetime) -> str:
    if not ts:
        return "?"
    s = int((now - datetime.fromisoformat(ts.replace("Z", "+00:00"))).total_seconds())
    return f"{s}s" if s < 120 else f"{s // 60}m" if s < 7200 else f"{s // 3600}h"


def _clip(text: Any, n: int = MSG_CHARS) -> str:
    t = " ".join(str(text or "").split())
    return t if len(t) <= n else t[: n - 3] + "..."


def k8s_pods(kubectl: Kubectl, namespace: str | None = None, selector: str | None = None) -> ToolResult:
    args = ["get", "pods", *_ns(namespace), "-o", "json"]
    if selector:
        if not SELECTOR_RE.match(selector):
            raise ToolError(f"invalid label selector {selector!r}")
        args += ["-l", selector]
    pods, now = _items(kubectl(args)), _now()
    rows = []
    for p in pods:
        meta, st = p.get("metadata", {}), p.get("status", {})
        statuses = st.get("containerStatuses") or []
        ready = sum(1 for c in statuses if c.get("ready"))
        restarts = sum(int(c.get("restartCount") or 0) for c in statuses)
        notes = []
        for c in statuses:
            waiting = (c.get("state") or {}).get("waiting")
            if waiting:
                notes.append(
                    f"{c['name']} waiting {waiting.get('reason')}: {_clip(waiting.get('message'), 120)}"
                )
            last = (c.get("lastState") or {}).get("terminated")
            if last:
                notes.append(
                    f"{c['name']} last exit {last.get('reason')} code {last.get('exitCode')}"
                    f" {_age(last.get('finishedAt'), now)} ago"
                )
        bad = st.get("phase") not in ("Running", "Succeeded") or ready < len(statuses) or restarts > 0
        rows.append(
            (
                not bad,
                -restarts,
                f"{'!' if bad else ' '} {meta.get('namespace')}/{meta.get('name')} {st.get('phase')}"
                f" ready {ready}/{len(statuses)} restarts {restarts}"
                f" age {_age(meta.get('creationTimestamp'), now)}"
                f" node {p.get('spec', {}).get('nodeName', '-')}" + "".join(f"\n    {n}" for n in notes),
            )
        )
    if not rows:
        return ToolResult(text="no pods match", raw={"count": 0})
    rows.sort(key=lambda r: (r[0], r[1]))
    lines = ["'!' marks pods not running, not ready, or restarting; problems first"]
    lines += [r[2] for r in rows[:POD_CAP]]
    if len(rows) > POD_CAP:
        lines.append(
            f"... {len(rows) - POD_CAP} more pods omitted (cap {POD_CAP}); narrow with namespace or selector"
        )
    return ToolResult(text="\n".join(lines), raw={"count": len(rows)})


def k8s_events(kubectl: Kubectl, namespace: str | None = None, minutes: int = 30) -> ToolResult:
    if not 1 <= minutes <= 1440:
        raise ToolError("minutes must be between 1 and 1440")
    events, now = _items(kubectl(["get", "events", *_ns(namespace), "-o", "json"])), _now()
    groups: dict[tuple[str, str, str], dict[str, Any]] = {}
    for e in events:
        if e.get("type") != "Warning":
            continue
        ts = (
            e.get("lastTimestamp") or e.get("eventTime") or (e.get("metadata") or {}).get("creationTimestamp")
        )
        if not ts:
            continue
        when = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        if (now - when).total_seconds() > minutes * 60:
            continue
        obj = e.get("involvedObject") or {}
        key = (str(e.get("reason")), f"{obj.get('kind')}/{obj.get('namespace')}/{obj.get('name')}", "")
        g = groups.setdefault(key, {"count": 0, "last": when, "message": e.get("message")})
        g["count"] += int(e.get("count") or 1)
        if when >= g["last"]:
            g["last"], g["message"] = when, e.get("message")
    if not groups:
        return ToolResult(text=f"no Warning events in the last {minutes} min", raw={"count": 0})
    ordered = sorted(groups.items(), key=lambda kv: kv[1]["last"], reverse=True)
    lines = [f"Warning events in the last {minutes} min, newest first (reason object x count: message):"]
    for (reason, obj, _), g in ordered[:EVENT_CAP]:
        lines.append(
            f"{reason} {obj} x{g['count']} {_age(g['last'].isoformat(), now)} ago: {_clip(g['message'])}"
        )
    if len(ordered) > EVENT_CAP:
        lines.append(f"... {len(ordered) - EVENT_CAP} more groups omitted")
    return ToolResult(text="\n".join(lines), raw={"count": len(ordered)})


def _images(spec: dict[str, Any]) -> str:
    return ", ".join(f"{c.get('name')}={c.get('image')}" for c in spec.get("containers") or [])


def k8s_rollouts(kubectl: Kubectl, namespace: str | None = None) -> ToolResult:
    ns = _ns(namespace)
    deploys = _items(kubectl(["get", "deployments", *ns, "-o", "json"]))
    rsets = _items(kubectl(["get", "replicasets", *ns, "-o", "json"]))
    now = _now()
    by_owner: dict[str, list[dict[str, Any]]] = {}
    for rs in rsets:
        for ref in (rs.get("metadata") or {}).get("ownerReferences") or []:
            if ref.get("kind") == "Deployment":
                by_owner.setdefault(ref.get("uid", ""), []).append(rs)
    if not deploys:
        return ToolResult(text="no deployments", raw={"count": 0})

    def last_change(d: dict[str, Any]) -> str:
        own = by_owner.get(d["metadata"].get("uid", ""), [])
        return max((r["metadata"].get("creationTimestamp", "") for r in own), default="")

    deploys.sort(key=last_change, reverse=True)
    lines = ["Deployments, most recently changed first; revisions newest first:"]
    for d in deploys[:DEPLOY_CAP]:
        meta, spec, st = d.get("metadata", {}), d.get("spec", {}), d.get("status", {})
        conds = {c.get("type"): c for c in st.get("conditions") or []}
        prog = conds.get("Progressing", {})
        avail = conds.get("Available", {})
        bad = (
            st.get("availableReplicas", 0) < spec.get("replicas", 1)
            or prog.get("reason") == "ProgressDeadlineExceeded"
        )
        lines.append(
            f"{'!' if bad else ' '} {meta.get('namespace')}/{meta.get('name')}"
            f" replicas {spec.get('replicas', 1)}"
            f" ready {st.get('readyReplicas', 0)} updated {st.get('updatedReplicas', 0)}"
            f" available {st.get('availableReplicas', 0)}; Progressing={prog.get('reason', '?')}"
            f" Available={avail.get('status', '?')}"
        )
        own = sorted(
            by_owner.get(meta.get("uid", ""), []),
            key=lambda r: int(
                (r["metadata"].get("annotations") or {}).get("deployment.kubernetes.io/revision", 0)
            ),
            reverse=True,
        )
        for r in own[:RS_PER_DEPLOY]:
            rev = (r["metadata"].get("annotations") or {}).get("deployment.kubernetes.io/revision", "?")
            cause = (r["metadata"].get("annotations") or {}).get("kubernetes.io/change-cause", "")
            lines.append(
                f"    rev {rev} {_age(r['metadata'].get('creationTimestamp'), now)} ago"
                f" replicas {r.get('status', {}).get('replicas', 0)}"
                f" {_images(r.get('spec', {}).get('template', {}).get('spec', {}))}"
                + (f" cause: {_clip(cause, 100)}" if cause else "")
            )
    if len(deploys) > DEPLOY_CAP:
        lines.append(f"... {len(deploys) - DEPLOY_CAP} more deployments omitted")
    return ToolResult(text="\n".join(lines), raw={"count": len(deploys)})


def _container_lines(spec: dict[str, Any]) -> list[str]:
    out = []
    for c in spec.get("containers") or []:
        res = c.get("resources") or {}
        env = c.get("env") or []
        names = [e.get("name") for e in env]
        secret_refs = [e.get("name") for e in env if (e.get("valueFrom") or {}).get("secretKeyRef")]
        out.append(
            f"  container {c.get('name')}: image {c.get('image')}; limits {res.get('limits', {})};"
            f" requests {res.get('requests', {})}"
        )
        argv = [*(c.get("command") or []), *(c.get("args") or [])]
        if argv:
            out.append(f"    command {_clip(' '.join(map(str, argv)), 160)}")
        if names:
            out.append(
                f"    env names (values hidden): {', '.join(map(str, names[:30]))}"
                + (f"; from Secrets: {', '.join(map(str, secret_refs))}" if secret_refs else "")
            )
        for probe in ("livenessProbe", "readinessProbe"):
            if c.get(probe):
                p = c[probe]
                target = p.get("httpGet") or p.get("tcpSocket") or p.get("exec") or {}
                out.append(
                    f"    {probe}: {json.dumps(target)[:120]} every {p.get('periodSeconds', 10)}s"
                    f" fail after {p.get('failureThreshold', 3)}"
                )
    return out


def k8s_describe(kubectl: Kubectl, kind: str, name: str, namespace: str | None = None) -> ToolResult:
    resource = KINDS.get(str(kind).lower())
    if resource is None:
        raise ToolError(f"kind must be one of {sorted(KINDS)}")
    if not NAME_RE.match(str(name)):
        raise ToolError(f"invalid name {name!r}")
    args = ["get", resource, name, "-o", "json"]
    if resource != "nodes":
        args += _ns(namespace or "default")
    obj = json.loads(kubectl(args))
    meta, spec, st = obj.get("metadata", {}), obj.get("spec", {}), obj.get("status", {})
    labels = {k: v for k, v in (meta.get("labels") or {}).items() if "hash" not in k}
    lines = [f"{kind} {meta.get('namespace', '')}/{meta.get('name')} labels {labels}"]
    if resource == "nodes":
        alloc = st.get("allocatable", {})
        lines.append(
            f"  allocatable cpu {alloc.get('cpu')} memory {alloc.get('memory')} pods {alloc.get('pods')}"
        )
    template = spec.get("template", {}).get("spec") if "template" in spec else spec
    if template and resource not in ("services", "nodes", "horizontalpodautoscalers"):
        lines += _container_lines(template)
    if resource == "services":
        lines.append(f"  type {spec.get('type')} selector {spec.get('selector')} ports {spec.get('ports')}")
    if resource == "horizontalpodautoscalers":
        lines.append(
            f"  min {spec.get('minReplicas')} max {spec.get('maxReplicas')}"
            f" current {st.get('currentReplicas')}"
        )
    for c in st.get("conditions") or []:
        lines.append(
            f"  condition {c.get('type')}={c.get('status')} {c.get('reason', '')}"
            f" {_clip(c.get('message'), 120)}"
        )
    for cs in st.get("containerStatuses") or []:
        lines.append(
            f"  status {cs.get('name')}: {json.dumps(cs.get('state'))[:160]}"
            f" restarts {cs.get('restartCount')}"
        )
        if cs.get("lastState"):
            lines.append(f"    last {json.dumps(cs.get('lastState'))[:200]}")
    return ToolResult(text="\n".join(lines), raw={"kind": resource, "name": meta.get("name")})


def k8s_logs(
    kubectl: Kubectl,
    pod: str,
    namespace: str | None = None,
    container: str | None = None,
    previous: bool = False,
    tail: int = 300,
) -> ToolResult:
    if not NAME_RE.match(str(pod)):
        raise ToolError(f"invalid pod name {pod!r}")
    if not 1 <= tail <= 2000:
        raise ToolError("tail must be between 1 and 2000")
    args = ["logs", pod, *_ns(namespace or "default"), f"--tail={tail}"]
    if container:
        if not NAME_RE.match(container):
            raise ToolError(f"invalid container name {container!r}")
        args += ["-c", container]
    if previous:
        args.append("--previous")
    lines = [ln for ln in kubectl(args).splitlines() if ln.strip()]
    if not lines:
        return ToolResult(text=f"no log lines for {pod}{' (previous container)' if previous else ''}")
    recent = [f"recent: {_clip(ln, 300)}" for ln in lines[-5:]]
    header = (
        f"{len(lines)} lines from {pod}{' (previous container)' if previous else ''}, last {tail} requested"
    )
    return ToolResult(text="\n".join([header, summarize.log_templates(lines, k=15), *recent]))


def argocd_apps(kubectl: Kubectl, namespace: str = "argocd") -> ToolResult:
    try:
        apps = _items(kubectl(["get", "applications.argoproj.io", *_ns(namespace), "-o", "json"]))
    except ToolError as e:
        if "the server doesn't have a resource type" in str(e):
            return ToolResult(text="Argo CD is not installed in this cluster (no Application resource type)")
        raise
    if not apps:
        return ToolResult(text=f"no Argo CD applications in namespace {namespace}")
    now = _now()
    lines = ["Argo CD applications: sync, health, and recent deploys (newest first):"]
    for a in apps[:DEPLOY_CAP]:
        meta, st = a.get("metadata", {}), a.get("status", {})
        sync, health = st.get("sync", {}), st.get("health", {})
        lines.append(
            f"{meta.get('name')}: sync {sync.get('status')} at {str(sync.get('revision', ''))[:10]},"
            f" health {health.get('status')}"
            + (f" ({_clip(health.get('message'), 100)})" if health.get("message") else "")
        )
        op = st.get("operationState") or {}
        if op:
            lines.append(f"    last operation {op.get('phase')}: {_clip(op.get('message'), 140)}")
        for h in sorted(st.get("history") or [], key=lambda h: h.get("deployedAt", ""), reverse=True)[:4]:
            src = h.get("source") or {}
            lines.append(
                f"    deployed {str(h.get('revision', ''))[:10]} {_age(h.get('deployedAt'), now)} ago"
                f" from {src.get('path', '')}@{src.get('targetRevision', '')}"
            )
    return ToolResult(text="\n".join(lines), raw={"count": len(apps)})


def _schema(props: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"type": "object", "properties": props, "additionalProperties": False}
    if required:
        out["required"] = required
    return out


_NS = {"type": "string", "description": "namespace; omit or 'all' for all namespaces"}


def make_tools(kubectl: Kubectl, *, argocd_namespace: str | None = None) -> list[Tool]:
    tools = [
        Tool(
            "k8s_pods",
            "Pods with phase, ready containers, restarts, waiting reasons (CrashLoopBackOff, "
            "ImagePullBackOff) and last termination (OOMKilled, exit code). Problem pods first, "
            "capped at 40.",
            _schema(
                {
                    "namespace": _NS,
                    "selector": {"type": "string", "description": "label selector, e.g. app=api"},
                }
            ),
            partial(k8s_pods, kubectl),
        ),
        Tool(
            "k8s_events",
            "Recent Warning events grouped by reason and object, with counts and the latest message "
            "(FailedScheduling, BackOff, Unhealthy, OOMKilling, FailedMount, ...). Newest first.",
            _schema(
                {
                    "namespace": _NS,
                    "minutes": {"type": "integer", "minimum": 1, "maximum": 1440, "default": 30},
                }
            ),
            partial(k8s_events, kubectl),
        ),
        Tool(
            "k8s_rollouts",
            "What changed: deployments, most recently changed first, with replica health, the "
            "Progressing condition and their recent revisions (age, image, change-cause).",
            _schema({"namespace": _NS}),
            partial(k8s_rollouts, kubectl),
        ),
        Tool(
            "k8s_describe",
            "One object in compact form: images, resource limits and requests, command, probes, env "
            "variable names (values hidden), conditions and container states. Secrets are never read.",
            _schema(
                {
                    "kind": {"type": "string", "enum": sorted(KINDS)},
                    "name": {"type": "string"},
                    "namespace": {"type": "string", "default": "default"},
                },
                ["kind", "name"],
            ),
            partial(k8s_describe, kubectl),
        ),
        Tool(
            "k8s_logs",
            "Recent log lines of one pod, summarized as templates plus the last 5 lines. Use "
            "previous=true for the container that crashed before the current restart.",
            _schema(
                {
                    "pod": {"type": "string"},
                    "namespace": {"type": "string", "default": "default"},
                    "container": {"type": "string"},
                    "previous": {"type": "boolean", "default": False},
                    "tail": {"type": "integer", "minimum": 1, "maximum": 2000, "default": 300},
                },
                ["pod"],
            ),
            partial(k8s_logs, kubectl),
        ),
    ]
    if argocd_namespace is not None:
        tools.append(
            Tool(
                "argocd_apps",
                "Argo CD applications: sync and health status, the last sync operation, and the "
                "most recent deploys (git revision, time, path). Read from the cluster.",
                _schema({}),
                partial(argocd_apps, kubectl, argocd_namespace),
            )
        )
    return tools

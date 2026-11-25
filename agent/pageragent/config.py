"""`pager.toml`: what Pager reads, which model it uses, and where reports go.

Every source is optional; a tool is offered to the model only when the source
it reads is configured. Secrets never go in the file: a field ending in `_env`
names the environment variable that holds the value. With no config file the
agent runs exactly as in the benchmark lab (`lab_config()`).

    [system]
    name = "shop"
    description = "gateway -> orders -> payments; Postgres and Redis are shared"
    [system.dependencies]          # optional service graph for dependency_health
    gateway = ["orders"]

    [sources.prometheus]           # any Prometheus-compatible API: Thanos, Mimir, VictoriaMetrics
    url = "http://prometheus:9090" #   (Mimir: http://mimir:9009/prometheus)
    service_label = "service"
    # tenant = "team-a"            # X-Scope-OrgID for Mimir/Cortex; loki and tempo take it too
    [sources.loki]                 # or [sources.elasticsearch] (also OpenSearch):
    url = "http://loki:3100"       #   url, index, time_field, message_field,
    service_label = "service_name" #   service_field, level_field, username + password_env or api_key_env
                                   # or [sources.victorialogs]: url, service_field, level_field,
                                   #   username + password_env or token_env, account_id, project_id
    [sources.tempo]                # or [sources.jaeger] / [sources.zipkin], url only
    url = "http://tempo:3200"
    # Through Grafana instead: one Viewer service-account token, and in each of
    # [sources.prometheus], [sources.loki] and [sources.tempo] replace url with
    # grafana_datasource = "<data source uid>"
    # [sources.grafana]
    # url = "https://grafana.example.com"
    # token_env = "PAGER_GRAFANA_TOKEN"
    [sources.postgres]             # use a read-only role
    dsn_env = "PAGER_PG_DSN"
    [sources.redis]
    url_env = "PAGER_REDIS_URL"
    [sources.docker]
    compose_project = "shop"
    [sources.kubernetes]           # through kubectl; use a read-only role
    context = "prod"
    argocd_namespace = "argocd"    # optional: read Argo CD sync history
    [sources.code]                 # commits and releases: github | gitlab | gitea
    provider = "github"
    token_env = "PAGER_GITHUB_TOKEN"   # read-only token
    [sources.code.services]
    checkout = "acme/checkout"
    orders = { repo = "acme/shop", path = "services/orders", branch = "main" }
    [sources.runbooks]
    dir = "runbooks"

    [model]
    backend = "openai"             # openrouter | anthropic | openai (any OpenAI-compatible API)
    name = "llama3.1"
    base_url = "http://localhost:11434/v1"
    timeout_s = 900                # per request; local models on a CPU are slow (default 180)

    [[notify]]
    type = "slack"                 # Slack-format incoming webhook (also Mattermost)
    url_env = "PAGER_SLACK_WEBHOOK"
    [[notify]]
    type = "ntfy"                  # push notification; url is server + topic
    url_env = "PAGER_NTFY_TOPIC_URL"
    [[notify]]
    type = "email"
    smtp_host = "smtp.example.com"
    username = "pager"
    password_env = "PAGER_SMTP_PASSWORD"
    from = "pager@example.com"
    to = ["oncall@example.com"]
    [[notify]]
    type = "gitea"                 # opens an issue with the full report
    url = "https://git.example.com"
    repo = "ops/incidents"
    token_env = "PAGER_GITEA_TOKEN"
    [[notify]]
    type = "gitlab"                # also opens an issue; url defaults to https://gitlab.com
    repo = "ops/sre/incidents"
    token_env = "PAGER_GITLAB_TOKEN"
    labels = ["pager", "incident"]
"""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import httpx

BACKENDS = ("openrouter", "anthropic", "openai")
NOTIFY_TYPES = (
    "file",
    "webhook",
    "slack",
    "ntfy",
    "email",
    "gitea",
    "gitlab",
    "teams",
    "discord",
    "github",
    "jira",
    "pagerduty_note",
)
_PROJECT = re.compile(r"^[A-Z][A-Z0-9_]{0,19}$")
_REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+$")
_NAME = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_TENANT = re.compile(r"^[A-Za-z0-9_.-]{1,150}(\|[A-Za-z0-9_.-]{1,150})*$")  # Mimir/Loki/Tempo org ids
_UID = re.compile(r"^[A-Za-z0-9_-]{1,40}$")  # Grafana data source uid
_LABEL = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")  # Prometheus/Loki label name; it is put into queries


class ConfigError(ValueError):
    """The config file is invalid; the message says which field and why."""


@dataclass(frozen=True)
class Grafana:
    """Reach Prometheus, Loki and Tempo through Grafana's data source proxy with one token."""

    url: str
    token: str

    def proxy(self, uid: str) -> str:
        return f"{self.url}/api/datasources/proxy/uid/{uid}"


@dataclass(frozen=True)
class Prometheus:
    url: str
    service_label: str = "service"
    tenant: str | None = None  # X-Scope-OrgID for Mimir, Cortex or a multi-tenant Thanos


@dataclass(frozen=True)
class Loki:
    url: str
    service_label: str = "service_name"
    tenant: str | None = None  # X-Scope-OrgID for multi-tenant Loki


@dataclass(frozen=True)
class Tempo:
    url: str
    tenant: str | None = None  # X-Scope-OrgID for multi-tenant Tempo


@dataclass(frozen=True)
class Elasticsearch:  # also OpenSearch: same _search API
    url: str
    index: str = "logs-*"
    time_field: str = "@timestamp"
    message_field: str = "message"
    service_field: str = "service.name"
    level_field: str = "log.level"
    username: str | None = None
    password: str | None = None
    api_key: str | None = None

    def headers(self) -> dict[str, str]:
        import base64

        if self.api_key:
            return {"Authorization": f"ApiKey {self.api_key}"}
        if self.username:
            token = base64.b64encode(f"{self.username}:{self.password or ''}".encode()).decode()
            return {"Authorization": f"Basic {token}"}
        return {}


@dataclass(frozen=True)
class VictoriaLogs:
    url: str
    service_field: str = "service.name"
    level_field: str = "level"
    username: str | None = None
    password: str | None = None
    token: str | None = None  # bearer token, e.g. behind vmauth
    account_id: int | None = None  # multitenancy headers
    project_id: int | None = None

    def headers(self) -> dict[str, str]:
        import base64

        h: dict[str, str] = {}
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        elif self.username:
            cred = base64.b64encode(f"{self.username}:{self.password or ''}".encode()).decode()
            h["Authorization"] = f"Basic {cred}"
        if self.account_id is not None:
            h["AccountID"] = str(self.account_id)
        if self.project_id is not None:
            h["ProjectID"] = str(self.project_id)
        return h


CODE_PROVIDERS = ("github", "gitlab", "gitea")
CODE_DEFAULT_URLS = {"github": "https://api.github.com", "gitlab": "https://gitlab.com"}


@dataclass(frozen=True)
class RepoRef:
    repo: str  # owner/name, or group/subgroup/name on GitLab
    path: str | None = None  # only commits touching this path (a monorepo service)
    branch: str | None = None  # default: the repository's default branch


@dataclass(frozen=True)
class CodeHost:
    provider: str
    url: str
    token: str | None = None
    services: dict[str, RepoRef] = field(default_factory=dict)

    def headers(self) -> dict[str, str]:
        if not self.token:
            return {}
        if self.provider == "gitlab":
            return {"PRIVATE-TOKEN": self.token}
        if self.provider == "gitea":
            return {"Authorization": f"token {self.token}"}
        return {"Authorization": f"Bearer {self.token}", "X-GitHub-Api-Version": "2022-11-28"}


@dataclass(frozen=True)
class Kubernetes:
    kubeconfig: str | None = None  # default: kubectl's own (KUBECONFIG or ~/.kube/config)
    context: str | None = None
    argocd_namespace: str | None = None  # set to read Argo CD Applications

    def base(self) -> list[str]:
        argv = ["kubectl"]
        if self.kubeconfig:
            argv += ["--kubeconfig", self.kubeconfig]
        if self.context:
            argv += ["--context", self.context]
        return argv


@dataclass(frozen=True)
class Sources:
    prometheus: Prometheus | None = None
    loki: Loki | None = None
    tempo: Tempo | None = None
    jaeger_url: str | None = None
    zipkin_url: str | None = None
    elasticsearch: Elasticsearch | None = None
    victorialogs: VictoriaLogs | None = None
    postgres_dsn: str | None = None
    redis_url: str | None = None
    compose_project: str | None = None
    runbooks_dir: str | None = None
    change_ledger: bool = False  # the lab's deploy/flag tables in Postgres (recent_changes, feature_flags)
    kubernetes: Kubernetes | None = None
    code: CodeHost | None = None
    grafana: Grafana | None = None

    def auth(self) -> httpx.Auth | None:
        """Per-store headers, each sent only to its own URL: the Grafana token to Grafana's
        proxy path, a tenant header to the store that names it. None when there are none."""
        rules: list[tuple[str, dict[str, str]]] = []
        if self.grafana is not None:
            rules.append(
                (
                    f"{self.grafana.url}/api/datasources/proxy/",
                    {"Authorization": f"Bearer {self.grafana.token}"},
                )
            )
        for store in (self.prometheus, self.loki, self.tempo):
            if store is not None and store.tenant:
                rules.append((store.url, {"X-Scope-OrgID": store.tenant}))
        if not rules:
            return None
        from .httpauth import ScopedHeaders

        return ScopedHeaders(rules)


@dataclass(frozen=True)
class System:
    name: str = "the system"
    description: str = ""
    dependencies: dict[str, list[str]] = field(default_factory=dict)


@dataclass(frozen=True)
class Model:
    backend: str = "openrouter"
    name: str | None = None
    base_url: str | None = None
    api_key: str | None = None
    providers: tuple[str, ...] = ()
    provider_fallbacks: bool = False
    effort: str = "medium"
    max_tokens: int = 4096
    timeout_s: float = 180.0  # per model request; raise it for local models on CPU


@dataclass(frozen=True)
class Notify:
    type: str
    url: str | None = None
    dir: str | None = None
    token: str | None = None  # ntfy access token, Gitea API token
    repo: str | None = None  # gitea: owner/name
    smtp_host: str | None = None
    smtp_port: int = 587
    starttls: bool = True
    username: str | None = None
    password: str | None = None
    sender: str | None = None
    recipients: tuple[str, ...] = ()
    project: str | None = None  # jira project key
    issue_type: str = "Task"
    labels: tuple[str, ...] = ()  # gitlab: issue labels


@dataclass(frozen=True)
class Server:
    host: str = "127.0.0.1"
    port: int = 8085
    reports_dir: str = "pager-reports"
    cooldown_s: float = 600.0  # the same alert group is investigated at most once per cooldown
    token: str | None = None  # shared token webhooks must send (Authorization: Bearer or X-Pager-Token)
    pagerduty_secret: str | None = None  # PagerDuty webhook signing secret


@dataclass(frozen=True)
class Config:
    system: System = field(default_factory=System)
    sources: Sources = field(default_factory=Sources)
    model: Model = field(default_factory=Model)
    notify: tuple[Notify, ...] = ()
    server: Server = field(default_factory=Server)
    max_llm_calls: int = 30
    deadline_s: float = 120.0
    max_cost_usd: float | None = None
    lab: bool = False  # the benchmark lab: its fixed prompt and tool set


def _table(d: dict[str, Any], key: str, where: str) -> dict[str, Any]:
    v = d.get(key, {})
    if not isinstance(v, dict):
        raise ConfigError(f"{where}{key} must be a table")
    return v


def _str(d: dict[str, Any], key: str, where: str, default: str | None = None) -> str | None:
    v = d.get(key, default)
    if v is not None and not isinstance(v, str):
        raise ConfigError(f"{where}{key} must be a string")
    return v


def _secret(d: dict[str, Any], key: str, where: str, env: dict[str, str]) -> str | None:
    """`key` or `key_env`; a plain secret value is refused for fields that hold credentials."""
    name = _str(d, f"{key}_env", where)
    if name is None:
        return _str(d, key, where)
    value = env.get(name)
    if not value:
        raise ConfigError(f"{where}{key}_env names {name}, which is not set")
    return value


def _url(value: str | None, where: str) -> str:
    if not value or not re.match(r"^https?://[^\s]+$", value):
        raise ConfigError(f"{where} must be an http(s) URL, got {value!r}")
    return value.rstrip("/")


_FIELD = re.compile(r"^[A-Za-z_@][A-Za-z0-9_.@-]*$")
_INDEX = re.compile(r"^[a-z0-9*][a-z0-9*._,-]*$")


def _elasticsearch(es: dict[str, Any], env: dict[str, str]) -> Elasticsearch:
    w = "sources.elasticsearch."
    fields = {}
    for key, default in (
        ("time_field", "@timestamp"),
        ("message_field", "message"),
        ("service_field", "service.name"),
        ("level_field", "log.level"),
    ):
        value = _str(es, key, w, default) or default
        if not _FIELD.match(value):
            raise ConfigError(f"{w}{key} must be a field name, got {value!r}")
        fields[key] = value
    index = _str(es, "index", w, "logs-*") or "logs-*"
    if not _INDEX.match(index):
        raise ConfigError(f"{w}index must be an index name or pattern, got {index!r}")
    return Elasticsearch(
        url=_url(_str(es, "url", w), f"{w}url"),
        index=index,
        username=_str(es, "username", w),
        password=_secret(es, "password", w, env) if "password_env" in es or "password" in es else None,
        api_key=_secret(es, "api_key", w, env) if "api_key_env" in es or "api_key" in es else None,
        **fields,
    )


def _victorialogs(vl: dict[str, Any], env: dict[str, str]) -> VictoriaLogs:
    w = "sources.victorialogs."
    fields = {}
    for key, default in (("service_field", "service.name"), ("level_field", "level")):
        value = _str(vl, key, w, default) or default
        if not _FIELD.match(value):
            raise ConfigError(f"{w}{key} must be a field name, got {value!r}")
        fields[key] = value
    tenant: dict[str, int] = {}
    for key in ("account_id", "project_id"):
        if key in vl:
            v = vl[key]
            if not isinstance(v, int) or isinstance(v, bool) or v < 0:
                raise ConfigError(f"{w}{key} must be a non-negative integer")
            tenant[key] = v
    return VictoriaLogs(
        url=_url(_str(vl, "url", w), f"{w}url"),
        username=_str(vl, "username", w),
        password=_secret(vl, "password", w, env) if "password_env" in vl or "password" in vl else None,
        token=_secret(vl, "token", w, env) if "token_env" in vl or "token" in vl else None,
        service_field=fields["service_field"],
        level_field=fields["level_field"],
        account_id=tenant.get("account_id"),
        project_id=tenant.get("project_id"),
    )


_CODE_REPO = re.compile(r"^[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)+$")  # GitLab subgroups too
_GITPATH = re.compile(r"^[A-Za-z0-9_.@+-]+(/[A-Za-z0-9_.@+-]+)*/?$")


def _code(cd: dict[str, Any], env: dict[str, str]) -> CodeHost:
    w = "sources.code."
    provider = _str(cd, "provider", w)
    if provider not in CODE_PROVIDERS:
        raise ConfigError(f"{w}provider must be one of {', '.join(CODE_PROVIDERS)}")
    url = _str(cd, "url", w, CODE_DEFAULT_URLS.get(provider))
    if not url:
        raise ConfigError(f"{w}url is required for {provider}")
    services: dict[str, RepoRef] = {}
    for svc, v in _table(cd, "services", w).items():
        where = f"{w}services.{svc}"
        ref = v if isinstance(v, dict) else {"repo": v}
        repo, path, branch = ref.get("repo"), ref.get("path"), ref.get("branch")
        if not _NAME.match(svc):
            raise ConfigError(f"{where}: service names use lowercase letters, digits and dashes")
        if not isinstance(repo, str) or not _CODE_REPO.match(repo) or ".." in repo:
            raise ConfigError(f"{where}: repo must be owner/name, got {repo!r}")
        for key, val in (("path", path), ("branch", branch)):
            if val is not None and (not isinstance(val, str) or not _GITPATH.match(val) or ".." in val):
                raise ConfigError(f"{where}: {key} must be a plain path, got {val!r}")
        services[svc] = RepoRef(repo, path, branch)
    if not services:
        raise ConfigError(f"{w}services must map at least one service to a repository")
    return CodeHost(
        provider=provider,
        url=_url(url.rstrip("/"), f"{w}url"),
        token=_secret(cd, "token", w, env) if "token_env" in cd or "token" in cd else None,
        services=services,
    )


def _email(n: dict[str, Any], where: str, env: dict[str, str]) -> Notify:
    host = _str(n, "smtp_host", where)
    if not host or not re.match(r"^[A-Za-z0-9.-]+$", host):
        raise ConfigError(f"{where}smtp_host must be a host name")
    sender = _str(n, "from", where)
    to = n.get("to", [])
    if not sender or not _EMAIL.match(sender):
        raise ConfigError(f"{where}from must be an email address")
    if not isinstance(to, list) or not to or not all(isinstance(x, str) and _EMAIL.match(x) for x in to):
        raise ConfigError(f"{where}to must be a non-empty list of email addresses")
    return Notify(
        "email",
        smtp_host=host,
        smtp_port=int(n.get("smtp_port", 587)),
        starttls=bool(n.get("starttls", True)),
        username=_str(n, "username", where),
        password=_secret(n, "password", where, env) if "password_env" in n or "password" in n else None,
        sender=sender,
        recipients=tuple(to),
    )


def _timeout(m: dict[str, Any]) -> float:
    t = m.get("timeout_s", 180)
    if not isinstance(t, int | float) or isinstance(t, bool) or not 10 <= t <= 3600:
        raise ConfigError("model.timeout_s must be a number of seconds from 10 to 3600")
    return float(t)


def parse(raw: dict[str, Any], env: dict[str, str] | None = None) -> Config:
    env = dict(os.environ) if env is None else env
    known = {"system", "sources", "model", "notify", "server", "limits"}
    if unknown := sorted(set(raw) - known):
        raise ConfigError(f"unknown top-level keys: {unknown}")
    sysd = _table(raw, "system", "")
    deps = _table(sysd, "dependencies", "system.")
    for svc, ds in deps.items():
        if not _NAME.match(svc) or not isinstance(ds, list) or not all(isinstance(x, str) for x in ds):
            raise ConfigError(f"system.dependencies.{svc} must be a list of service names")
    system = System(
        name=_str(sysd, "name", "system.", "the system") or "the system",
        description=_str(sysd, "description", "system.", "") or "",
        dependencies={k: list(v) for k, v in deps.items()},
    )

    src = _table(raw, "sources", "")
    gf = _table(src, "grafana", "sources.")
    grafana = None
    if gf:
        token = _secret(gf, "token", "sources.grafana.", env)
        if not token:
            raise ConfigError("sources.grafana needs token_env (a Viewer service account token)")
        grafana = Grafana(_url(_str(gf, "url", "sources.grafana."), "sources.grafana.url").rstrip("/"), token)

    def source_url(table: dict[str, Any], name: str) -> str:
        """A store's own url, or Grafana's proxy for the data source named by grafana_datasource."""
        uid = table.get("grafana_datasource")
        if uid is None:
            return _url(_str(table, "url", f"sources.{name}."), f"sources.{name}.url")
        if "url" in table:
            raise ConfigError(f"sources.{name}: set url or grafana_datasource, not both")
        if not isinstance(uid, str) or not _UID.match(uid):
            raise ConfigError(f"sources.{name}.grafana_datasource must be a data source uid, got {uid!r}")
        if grafana is None:
            raise ConfigError(f"sources.{name}.grafana_datasource needs a [sources.grafana] section")
        return grafana.proxy(uid)

    def tenant(table: dict[str, Any], name: str) -> str | None:
        t = table.get("tenant")
        if t is None:
            return None
        if "grafana_datasource" in table:
            raise ConfigError(f"sources.{name}.tenant: set the tenant in Grafana's data source instead")
        if not isinstance(t, str) or not _TENANT.match(t):
            raise ConfigError(
                f"sources.{name}.tenant must be a tenant id (letters, digits, - _ . | for several)"
            )
        return t

    prom = _table(src, "prometheus", "sources.")
    loki = _table(src, "loki", "sources.")
    tempo = _table(src, "tempo", "sources.")
    jaeger = _table(src, "jaeger", "sources.")
    zipkin = _table(src, "zipkin", "sources.")
    es = _table(src, "elasticsearch", "sources.")
    vl = _table(src, "victorialogs", "sources.")
    pg = _table(src, "postgres", "sources.")
    rd = _table(src, "redis", "sources.")
    k8s = _table(src, "kubernetes", "sources.")
    code = _table(src, "code", "sources.")
    sources = Sources(
        prometheus=Prometheus(
            source_url(prom, "prometheus"),
            _str(prom, "service_label", "sources.prometheus.", "service") or "service",
            tenant(prom, "prometheus"),
        )
        if prom
        else None,
        loki=Loki(
            source_url(loki, "loki"),
            _str(loki, "service_label", "sources.loki.", "service_name") or "service_name",
            tenant(loki, "loki"),
        )
        if loki
        else None,
        tempo=Tempo(source_url(tempo, "tempo"), tenant(tempo, "tempo")) if tempo else None,
        jaeger_url=_url(_str(jaeger, "url", "sources.jaeger."), "sources.jaeger.url") if jaeger else None,
        zipkin_url=_url(_str(zipkin, "url", "sources.zipkin."), "sources.zipkin.url") if zipkin else None,
        elasticsearch=_elasticsearch(es, env) if es else None,
        victorialogs=_victorialogs(vl, env) if vl else None,
        postgres_dsn=_secret(pg, "dsn", "sources.postgres.", env) if pg else None,
        redis_url=_secret(rd, "url", "sources.redis.", env) if rd else None,
        compose_project=_str(_table(src, "docker", "sources."), "compose_project", "sources.docker."),
        runbooks_dir=_str(_table(src, "runbooks", "sources."), "dir", "sources.runbooks."),
        change_ledger=bool(pg.get("change_ledger", False)),
        kubernetes=Kubernetes(
            kubeconfig=_str(k8s, "kubeconfig", "sources.kubernetes."),
            context=_str(k8s, "context", "sources.kubernetes."),
            argocd_namespace=_str(k8s, "argocd_namespace", "sources.kubernetes."),
        )
        if "kubernetes" in src
        else None,
        code=_code(code, env) if code else None,
        grafana=grafana,
    )
    for where, lab in (
        ("sources.prometheus.service_label", sources.prometheus and sources.prometheus.service_label),
        ("sources.loki.service_label", sources.loki and sources.loki.service_label),
    ):
        if lab and not _LABEL.match(lab):
            raise ConfigError(f"{where} must be a label name, got {lab!r}")
    if sum(x is not None for x in (sources.tempo, sources.jaeger_url, sources.zipkin_url)) > 1:
        raise ConfigError("configure one trace store: sources.tempo, sources.jaeger or sources.zipkin")
    if sum(x is not None for x in (sources.loki, sources.elasticsearch, sources.victorialogs)) > 1:
        raise ConfigError(
            "configure one log store: sources.loki, sources.elasticsearch or sources.victorialogs"
        )
    if pg and not sources.postgres_dsn:
        raise ConfigError("sources.postgres needs dsn_env (or dsn)")
    if rd and not sources.redis_url:
        raise ConfigError("sources.redis needs url_env (or url)")

    m = _table(raw, "model", "")
    backend = _str(m, "backend", "model.", "openrouter") or "openrouter"
    if backend not in BACKENDS:
        raise ConfigError(f"model.backend must be one of {BACKENDS}")
    base_url = _str(m, "base_url", "model.")
    if backend == "openai" and not base_url:
        raise ConfigError("model.backend = 'openai' needs model.base_url (any OpenAI-compatible API)")
    providers = m.get("providers", [])
    if not isinstance(providers, list) or not all(isinstance(p, str) for p in providers):
        raise ConfigError("model.providers must be a list of strings")
    model = Model(
        backend=backend,
        name=_str(m, "name", "model."),
        base_url=_url(base_url, "model.base_url") if base_url else None,
        api_key=_secret(m, "api_key", "model.", env) if "api_key_env" in m or "api_key" in m else None,
        providers=tuple(providers),
        provider_fallbacks=bool(m.get("provider_fallbacks", False)),
        effort=_str(m, "effort", "model.", "medium") or "medium",
        max_tokens=int(m.get("max_tokens", 4096)),
        timeout_s=_timeout(m),
    )

    notify_raw = raw.get("notify", [])
    if not isinstance(notify_raw, list):
        raise ConfigError("notify must be an array of tables ([[notify]])")
    notify = []
    for i, n in enumerate(notify_raw):
        where = f"notify[{i}]."
        kind = _str(n, "type", where)
        if kind not in NOTIFY_TYPES:
            raise ConfigError(f"{where}type must be one of {NOTIFY_TYPES}")
        if kind == "file":
            notify.append(Notify("file", dir=_str(n, "dir", where, "pager-reports")))
        elif kind == "email":
            notify.append(_email(n, where, env))
        elif kind == "gitea":
            repo = _str(n, "repo", where)
            if not repo or not _REPO.match(repo):
                raise ConfigError(f"{where}repo must be owner/name")
            token = _secret(n, "token", where, env)
            if not token:
                raise ConfigError(f"{where}token_env is required (a Gitea access token)")
            notify.append(
                Notify("gitea", url=_url(_str(n, "url", where), f"{where}url"), repo=repo, token=token)
            )
        elif kind == "gitlab":
            repo = _str(n, "repo", where)
            if not repo or not _CODE_REPO.match(repo) or ".." in repo:
                raise ConfigError(f"{where}repo must be the project path, e.g. group/project")
            token = _secret(n, "token", where, env)
            if not token:
                raise ConfigError(f"{where}token_env is required (a GitLab token with the api scope)")
            labels = n.get("labels", ["pager"])
            if not isinstance(labels, list) or not all(
                isinstance(x, str) and x and "," not in x and len(x) <= 100 for x in labels
            ):
                raise ConfigError(f"{where}labels must be a list of label names without commas")
            notify.append(
                Notify(
                    "gitlab",
                    url=_url(_str(n, "url", where, "https://gitlab.com"), f"{where}url").rstrip("/"),
                    repo=repo,
                    token=token,
                    labels=tuple(labels),
                )
            )
        elif kind == "github":
            repo = _str(n, "repo", where)
            if not repo or not _REPO.match(repo):
                raise ConfigError(f"{where}repo must be owner/name")
            token = _secret(n, "token", where, env)
            if not token:
                raise ConfigError(f"{where}token_env is required (a token that can create issues)")
            base = _url(
                _str(n, "url", where, "https://api.github.com"), f"{where}url"
            )  # GitHub Enterprise: its API URL
            notify.append(Notify("github", url=base, repo=repo, token=token))
        elif kind == "jira":
            project, email = _str(n, "project", where), _str(n, "email", where)
            if not project or not _PROJECT.match(project):
                raise ConfigError(f"{where}project must be a Jira project key such as OPS")
            if not email or not _EMAIL.match(email):
                raise ConfigError(f"{where}email must be the Jira account's email address")
            token = _secret(n, "token", where, env)
            if not token:
                raise ConfigError(f"{where}token_env is required (a Jira API token)")
            notify.append(
                Notify(
                    "jira",
                    url=_url(_str(n, "url", where), f"{where}url"),
                    project=project,
                    sender=email,
                    token=token,
                    issue_type=_str(n, "issue_type", where, "Task") or "Task",
                )
            )
        elif kind == "pagerduty_note":
            email = _str(n, "from", where)
            if not email or not _EMAIL.match(email):
                raise ConfigError(
                    f"{where}from must be the email of a PagerDuty user (sent as the From header)"
                )
            token = _secret(n, "token", where, env)
            if not token:
                raise ConfigError(f"{where}token_env is required (a PagerDuty REST API key)")
            base = _url(_str(n, "url", where, "https://api.pagerduty.com"), f"{where}url")
            notify.append(Notify("pagerduty_note", url=base, sender=email, token=token))
        else:  # webhook, slack, ntfy, teams, discord: a URL that may itself be a secret
            token = (
                _secret(n, "token", where, env)
                if kind == "ntfy" and ("token_env" in n or "token" in n)
                else None
            )
            notify.append(Notify(kind, url=_url(_secret(n, "url", where, env), f"{where}url"), token=token))

    s = _table(raw, "server", "")
    server = Server(
        host=_str(s, "host", "server.", "127.0.0.1") or "127.0.0.1",
        port=int(s.get("port", 8085)),
        reports_dir=_str(s, "reports_dir", "server.", "pager-reports") or "pager-reports",
        cooldown_s=float(s.get("cooldown_s", 600)),
        token=_secret(s, "token", "server.", env) if "token_env" in s or "token" in s else None,
        pagerduty_secret=_secret(s, "pagerduty_secret", "server.", env)
        if "pagerduty_secret_env" in s or "pagerduty_secret" in s
        else None,
    )
    if server.host not in ("127.0.0.1", "localhost", "::1") and not server.token:
        raise ConfigError(
            "server.host is reachable from other machines; set server.token_env so webhooks must authenticate"
        )
    lim = _table(raw, "limits", "")
    cost = lim.get("max_cost_usd")
    return Config(
        system=system,
        sources=sources,
        model=model,
        notify=tuple(notify),
        server=server,
        max_llm_calls=int(lim.get("max_llm_calls", 30)),
        deadline_s=float(lim.get("deadline_s", 120)),
        max_cost_usd=float(cost) if cost is not None else None,
    )


def load(path: str | Path, env: dict[str, str] | None = None) -> Config:
    try:
        raw = tomllib.loads(Path(path).read_text())
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path}: {e}") from e
    return parse(raw, env)


def lab_config() -> Config:
    """The benchmark lab, as the agent has always seen it."""
    return Config(
        system=System(name="the benchmark lab"),
        sources=Sources(
            prometheus=Prometheus("http://127.0.0.1:9090"),
            loki=Loki("http://127.0.0.1:3100"),
            tempo=Tempo("http://127.0.0.1:3200"),
            postgres_dsn="postgresql://pager_ro:pager_ro@127.0.0.1:5432/shop",
            redis_url="redis://pager_ro:pager_ro@127.0.0.1:6379/0",
            compose_project="pager",
            runbooks_dir="runbooks",
            change_ledger=True,
        ),
        lab=True,
    )

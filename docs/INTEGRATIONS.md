# Integrations

Where Pager sits once installed: between your alerting and your on-call people.
An alert goes to people as usual and, in parallel, to Pager. Pager investigates
with read-only access and posts a cited report where people already look. A fix
runs only after a person approves it.

```
your systems ─▶ monitoring ─▶ alerting ──(webhook)──▶ pager serve
                    ▲                                     │ reads, read-only
                    └─────────────────────────────────────┤
                                                          ▼
                                  report file · JSON webhook · chat (Slack format)
```

Configure it with one file, `pager.toml` ([example for the lab](../examples/lab.pager.toml),
reference in [config.py](../agent/pageragent/config.py)). A tool is offered to the model only
when its source is configured. Secrets are never in the file: a field ending in `_env` names
the environment variable that holds them.

```bash
pager check --config pager.toml        # reach every source; warns if a DB role could write
pager investigate --config pager.toml --alert alert.json
pager serve --config pager.toml        # POST /alerts  (Alertmanager or Grafana webhook body)
```

## Status

**Works** means built and tested here against the real software. **Planned** means not built yet.
Vendor services that need an account will be marked "untested against the live service"
until someone runs them with one.

| Kind | Platform | Status |
|---|---|---|
| Alert source | Prometheus Alertmanager webhook | Works (real webhook body, E26) |
| Alert source | Grafana Alerting webhook | Works (payload shape, unit-tested) |
| Alert source | Uptime Kuma webhook (`/alerts/uptime_kuma`; DOWN pages, UP ignored) | Works on Uptime Kuma 1.23.16 (E30) |
| Alert source | Zabbix, through Pager's media type ([examples/zabbix](../examples/zabbix); new problems page, recoveries and updates do not) | Works on Zabbix 7.0.32 (E31) |
| Alert source | PagerDuty v3 webhooks (`incident.triggered`, signature checked) | Built from docs; untested against the live service |
| Alert source | Opsgenie alert webhooks (`Create`) | Built from docs; untested against the live service |
| Alert source | Datadog webhooks with Pager's payload template (below) | Built from docs; untested against the live service |
| Alert source | incident.io | Planned |
| Metrics | Prometheus (E26) and VictoriaMetrics (E28) | Works |
| Metrics | Thanos Query; Mimir with `tenant` (X-Scope-OrgID) | Works on Thanos 0.39 and Mimir 2.17 (E36) |
| Logs | Loki | Works (E26) |
| Logs | Elasticsearch 8, OpenSearch 2 (configurable index and field names, basic or API-key auth) | Works (E28) |
| Logs | VictoriaLogs (LogsQL query API; configurable service and level fields, basic or bearer auth, AccountID/ProjectID tenants) | Works on VictoriaLogs 1.54 (E32) |
| Traces | Tempo | Works (E26) |
| Traces | Jaeger 2, Zipkin 3 | Works (E28) |
| Gateway | Prometheus, Loki and Tempo through Grafana's data source proxy, one Viewer token | Works on Grafana 12.1 (E35) |
| Changes | Pager's deploy and flag ledger (Postgres) | Works (lab) |
| Changes | Kubernetes rollout history (revisions, images, change-cause) | Works (k3s, E27) |
| Changes | Argo CD sync history (read from Application objects) | Works for reading (real CRD and role, E27); not yet run against a live Argo CD controller |
| Changes | Gitea and GitLab commits (with changed files) and releases, by service, path and branch (`code_changes`) | Works on Gitea 1.22.6 and gitlab.com (E33) |
| Changes | GitHub and GitHub Enterprise commits and releases (`code_changes`) | Built from docs; untested against the live service |
| Runtime | Docker Compose | Works |
| Runtime | Kubernetes: pods, warning events, describe, logs; read-only role in `deploy/kubernetes` | Works (k3s, E27) |
| Datastores | Postgres (read-only role), Redis streams (read-only ACL user) | Works (E26) |
| Output | Markdown report file, JSON webhook | Works (E26) |
| Output | Slack-format incoming webhook | Works on Mattermost 10.5 (E29); Slack itself untested |
| Output | ntfy push notification (title, priority, click-through link, optional token) | Works (E29) |
| Output | Email over SMTP (STARTTLS, login) | Works with Mailpit (E29); TLS and login unit-tested only |
| Output | Gitea issue with the full report and postmortem draft | Works (E29) |
| Output | GitLab issues (projects in subgroups, labels; gitlab.com or self-managed) | Works on GitLab CE 18.5.2 (E34) |
| Output | Microsoft Teams (Workflows webhook, Adaptive Card) | Built from docs; untested against the live service |
| Output | Discord webhook (mentions disabled) | Built from docs; untested against the live service |
| Output | GitHub issues (also GitHub Enterprise via `url`) | Built from docs; untested against the live service |
| Output | Jira issues (REST v2) | Built from docs; untested against the live service |
| Output | PagerDuty note on the incident that triggered Pager | Built from docs; untested against the live service |
| Model | OpenRouter, Anthropic | Works |
| Model | Any OpenAI-compatible API (Ollama, vLLM, OpenAI); `timeout_s` for slow servers | Runs end to end on Ollama 0.12 (E37), but `qwen2.5:3b` on 4 CPU cores produced no report in 2 runs: use a larger model, ideally on a GPU |

## Milestones

1. **Foundation** (done): `pager.toml`, tools chosen from configured sources, a prompt built
   from the config, `pager check | investigate | serve`, Alertmanager and Grafana in,
   file, webhook and Slack-format out, OpenAI-compatible models.
2. **Kubernetes and deploy history** (done): six read-only tools through `kubectl`
   (get, logs and `auth can-i` only), a recommended read-only role, and `pager check`
   refusing credentials that can write. Tested on k3s (E27).
3. **More backends** (done): Elasticsearch and OpenSearch behind `logs_search`, Jaeger and
   Zipkin behind `traces_search` and `trace_get`, VictoriaMetrics through the Prometheus API.
   One store per kind; the model sees the same tools whichever is configured (E28).
4. **Chat and tickets** (done): Mattermost, ntfy, email and Gitea issues, each checked on the
   receiving server (E29).
5. **Vendor adapters from documentation** (done): PagerDuty, Opsgenie and Datadog in;
   Teams, Discord, GitHub, Jira and PagerDuty notes out. Their tests use payloads written
   from the vendors' documentation, so each stays "untested against the live service"
   until someone runs it with an account.

## Through Grafana

When Pager may not reach Prometheus, Loki or Tempo directly, give it one Grafana service
account with the Viewer role and name the data sources by uid (Connections → Data sources,
the uid is in the URL):

```toml
[sources.grafana]
url = "https://grafana.example.com"
token_env = "PAGER_GRAFANA_TOKEN"
[sources.prometheus]
grafana_datasource = "prometheus-uid"
[sources.loki]
grafana_datasource = "loki-uid"
[sources.tempo]
grafana_datasource = "tempo-uid"
```

The token is sent only to Grafana's `/api/datasources/proxy/` path, never to other hosts (E35).

## Code changes

```toml
[sources.code]
provider = "gitlab"                 # github | gitlab | gitea (also Forgejo)
url = "https://gitlab.example.com"  # optional for github and gitlab.com
token_env = "PAGER_CODE_TOKEN"      # optional for public repositories
[sources.code.services]
payments = "shop/payments"
orders = { repo = "shop/monorepo", path = "services/orders", branch = "main" }
```

For GitLab issues (`[[notify]] type = "gitlab"`, `repo = "group/sub/project"`), use a bot user
with the Reporter role on that project and a token with the `api` scope: the scope is broad,
the role is what keeps it to creating issues (E34).

Give Pager a read-only token: on GitHub a fine-grained token with Contents: read, on GitLab
`read_api`, on Gitea `read:repository`. `pager check` confirms each repository is readable.
Releases are listed for the whole repository even when a service is a path within it.

## Securing `pager serve`

Webhooks can carry a shared token, from `server.token_env`:

- Alertmanager: `http_config: {authorization: {credentials_file: ...}}` on the webhook
  receiver sends `Authorization: Bearer <token>`.
- Grafana: a webhook contact point with the Authorization header set to `Bearer <token>`.
- Opsgenie and Datadog: a custom header `X-Pager-Token: <token>`.
- Uptime Kuma: a Webhook notification to `http://<pager>/alerts/uptime_kuma`, body
  "Preset - application/json", Additional Headers `{"X-Pager-Token": "<token>"}`. A monitor
  tag named `service` sets the service Pager investigates; otherwise the monitor's name does.
- Zabbix: import [examples/zabbix/pager-mediatype.yaml](../examples/zabbix/pager-mediatype.yaml)
  (Alerts → Media types → Import), set its `url` to `http://<pager>/alerts/zabbix` and `token`
  to the server token, enable it, give a user a "Pager" media, and add a trigger action that
  sends to that user. A problem tag named `service` sets the service; otherwise the host does.
- PagerDuty: set `server.pagerduty_secret_env` to the webhook's signing secret; Pager checks
  `X-PagerDuty-Signature` (HMAC-SHA256 of the body) instead of the token.

`GET /reports/<id>` needs the same token when one is set. If `server.host` is anything other
than localhost, Pager refuses to start without a token.

## Datadog payload template

Datadog lets you design the webhook body; Pager expects this one (Integrations → Webhooks):

```json
{
  "id": "$ID",
  "title": "$EVENT_TITLE",
  "alert_transition": "$ALERT_TRANSITION",
  "priority": "$PRIORITY",
  "tags": "$TAGS",
  "body": "$EVENT_MSG",
  "link": "$LINK",
  "date": "$DATE"
}
```

Tags such as `service:payments` become alert labels; only `Triggered` and `Re-Triggered`
transitions start an investigation.

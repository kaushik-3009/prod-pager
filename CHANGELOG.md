# Changelog

## v0.6.0: installable, with a demo (2026-12-03)

- Installable: `pip install "git+https://github.com/kaushik-3009/prod-pager"`, a container
  image (`Dockerfile`: `pager` and `kubectl`, non-root, health check, optional CA for
  TLS-inspecting proxies), and an example config (`examples/pager.toml`); install and setup
  were followed step by step in a clean environment (E39).
- `pager demo`: a fictional shop's incident, investigated with nothing to set up. Live with an
  API key or a `[model]`; otherwise a recorded live run is replayed.
- `pager --version`.
- `pager check` shows a failing source's own reason, such as Loki's "Ingester not ready".
- A release workflow that tags each new version, writes release notes from this file and
  publishes the image to ghcr.io.
- `examples/pager.toml` and `examples/datadog-webhook.json`; `SECURITY.md`.

## v0.5.0: more integrations, each tried against the real software (2026-11-25)

- Uptime Kuma webhook input at `/alerts/uptime_kuma`: DOWN heartbeats start an investigation,
  monitor tags become labels, and credentials and query strings are stripped from monitor
  URLs before the model sees them. Checked on Uptime Kuma 1.23.16 (E30).
- Zabbix input at `/alerts/zabbix` with an importable webhook media type
  (`examples/zabbix`): new problems start an investigation, recoveries and acknowledgements
  do not, and problem tags become labels. Checked on Zabbix 7.0.32 (E31).
- VictoriaLogs as a log store behind `logs_search` (`[sources.victorialogs]`): exact service
  match, any-case levels, phrase search, tenants, and a `pager check` that runs a real query.
  Checked on VictoriaLogs 1.54 (E32).
- `code_changes`, a read-only tool for what changed in the code: commits with the files they
  touched, and releases, per service (optionally a monorepo path and branch) from GitHub,
  GitLab or Gitea (`[sources.code]`, ADR-0016). Checked on Gitea 1.22.6 and gitlab.com (E33);
  GitHub built from its documentation.
- GitLab issue output (`[[notify]] type = "gitlab"`), including projects in subgroups and labels.
  Checked on GitLab CE 18.5.2 (E34).
- Prometheus, Loki and Tempo through Grafana's data source proxy (`[sources.grafana]` and
  `grafana_datasource = "<uid>"`), with one Viewer token sent only to that proxy path.
  Checked on Grafana 12.1 with the stores unreachable except through Grafana (E35).
- Thanos and Mimir behind the Prometheus tools, and a `tenant` setting (`X-Scope-OrgID`) for
  Mimir, Cortex, Loki and Tempo, sent only to the store that names it. Checked on Thanos 0.39
  and Mimir 2.17 (E36).
- `model.timeout_s` for OpenAI-compatible servers (default 180 s). A local model on a CPU timed
  out on the final-report request, which re-reads the whole conversation (E37).
- A local model through Ollama, tried end to end on a live fault: `qwen2.5:3b` on 4 CPU cores
  produced no report in two runs (E37). Pager works with local models; that one is too small.
- Argo CD checked with its controller running: real syncs from an in-cluster git server, read
  through the read-only role, and one investigation that named the bad commit and the last
  healthy revision (E38).
- Fixed: `pager check` runs a real Prometheus query. It read build info, which Mimir serves
  without a tenant, so it passed configs whose every query would fail (E36).
- Fixed: the Loki level filter now matches any case. Loki's own detected level is lowercase,
  so `level: ERROR` found nothing outside the lab (E35).
- Fixed: the Gitea and GitHub issue targets again accept only `owner/name` repositories; a pattern
  added for code hosts had loosened them.

## v0.4.0: run Pager on your own system (2026-11-19)

Pager runs against any system, not only the benchmark lab
(`examples/pager.toml`):
`pager.toml`, `pager check | investigate | serve`, Alertmanager and Grafana webhooks,
Markdown, JSON-webhook and Slack-format outputs, OpenAI-compatible models (E26).
Kubernetes: pods, warning events, rollout history, describe, logs and Argo CD
history through `kubectl` with a read-only role (E27, ADR-0014).
More stores behind the same tools: Elasticsearch and OpenSearch logs, Jaeger and
Zipkin traces, VictoriaMetrics metrics (E28). Lab tool definitions are frozen by a test.
More outputs: ntfy push, email over SMTP, Gitea issues; Slack-format messages
checked on Mattermost (E29).
Vendor adapters built from documentation (untested against the live services):
PagerDuty, Opsgenie and Datadog webhooks in; Teams, Discord, GitHub issues, Jira
and PagerDuty notes out. `pager serve` can require a shared token, checks
PagerDuty signatures, and refuses to listen beyond localhost without a token (ADR-0015).

## v0.3.0: benchmark and portfolio release (2026-11-18)

**Commit `db16aca`** on `main` (merge of PR #2). The lab-only version of Pager, as
published on [prod-pager.vercel.app](https://prod-pager.vercel.app) and described in the
[case study](https://prod-pager.vercel.app/case-study).

- Seven-service Go lab, 26 faults with ground truth, offline scorer and evidence ledger (E1–E14).
- Read-only investigation agent with 16 tools, cited reports and approval-gated fixes.
- Phase 1 hardening: request size measured as sent, a report on every limit, bare
  citations, metric discovery, queue inspection, fix-must-match-diagnosis
  (ADR-0010 to ADR-0012).
- GLM re-run on 20 faults (E22, E24), ground-truth convention change (E23),
  confidence track record on the approval page (E25).

In this version the agent runs only against the benchmark lab.

To get exactly this version: `git checkout db16aca`.

## v0.2: product prototype

Tag `archive/product-0.2`: the product site, desktop launchers and per-study scripts,
before the November 2026 cleanup.

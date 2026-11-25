# Quickstart

Five steps, about five minutes. You need Python 3.12+ or Docker. Pager only reads from
your systems; nothing it does changes them.

## 1. Install

```bash
python3 -m venv ~/.pager && ~/.pager/bin/pip install "git+https://github.com/kaushik-3009/prod-pager"
export PATH="$HOME/.pager/bin:$PATH"
pager --version
```

Or build the container image (it includes `kubectl` for the Kubernetes tools):

```bash
git clone https://github.com/kaushik-3009/prod-pager && docker build -t pager prod-pager
```

With Docker, put `docker run --rm -it pager` wherever this guide says `pager`.

## 2. Watch it investigate

```bash
pager demo
```

A small fictional shop starts on your machine (metrics, logs and a code host for three
services), a page fires, and Pager investigates: which service broke, which change did it,
and what to roll back, with every claim citing a tool result (E1, E2, ...).

Without an API key the demo replays a recorded live run, and says so. To watch a model
investigate live, set a key first (one investigation costs about a tenth of a cent):

```bash
export OPENROUTER_API_KEY=...     # or ANTHROPIC_API_KEY
pager demo
```

## 3. Point it at your system

Write `pager.toml` with the sources you have. Pager only offers the model tools for the
sources you configure.

```toml
[system]
name = "shop"
description = "checkout calls orders; orders calls payments"

[sources.prometheus]
url = "http://prometheus:9090"
service_label = "service"          # the label that names a service in your metrics

[sources.loki]                     # optional
url = "http://loki:3100"

[model]
backend = "openrouter"             # or anthropic, or openai for any OpenAI-compatible server
name = "z-ai/glm-5.3-flash"

[limits]
max_cost_usd = 0.05                # per investigation

[[notify]]
type = "file"
dir = "pager-reports"
```

Then check it. `pager check` runs a real query against each source and makes no model call:

```bash
pager check --config pager.toml
```

Every line should start with `ok`. A failing line gives the source's own reason; Loki and
Tempo report themselves not ready for a minute or two after they start. Traces, Kubernetes,
Argo CD, databases, code hosts, Grafana and more are in [INTEGRATIONS.md](INTEGRATIONS.md).

## 4. Investigate one alert

Save an alert in Alertmanager's format as `alert.json`:

```json
{"alerts": [{"status": "firing",
  "labels": {"alertname": "HighErrorRate", "service": "checkout", "severity": "page"},
  "annotations": {"summary": "checkout: more than 5% of requests failing"}}]}
```

```bash
pager investigate --config pager.toml --alert alert.json
```

The report is in `pager-reports/`: root cause, evidence for and against each hypothesis,
a proposed fix that waits for a person, and a postmortem draft.

## 5. Receive alerts

Add a server section with a token (Pager will not listen beyond localhost without one):

```toml
[server]
host = "0.0.0.0"
port = 8085
token_env = "PAGER_SERVER_TOKEN"
```

```bash
export PAGER_SERVER_TOKEN=$(openssl rand -hex 16)
pager serve --config pager.toml
```

With Docker:

```bash
docker run -d -p 8085:8085 -v "$PWD/pager.toml:/etc/pager/pager.toml:ro" \
  -e PAGER_SERVER_TOKEN -e OPENROUTER_API_KEY pager
```

Point Alertmanager at it, next to your existing receivers:

```yaml
receivers:
  - name: pager
    webhook_configs:
      - url: http://pager:8085/alerts
        http_config:
          authorization: {credentials: <the token>}
```

Grafana, Uptime Kuma, Zabbix, PagerDuty, Opsgenie and Datadog are covered in
[INTEGRATIONS.md](INTEGRATIONS.md). Send reports to Slack, Teams, email, issues and more
with further `[[notify]]` sections.

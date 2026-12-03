<h1 align="center">Pager</h1>

<p align="center">
  <b>An on-call agent that investigates alerts with read-only tools and cites the evidence for every claim, measured on live injected faults.</b>
</p>

<p align="center">
  <img alt="Version 0.5.0" src="https://img.shields.io/badge/version-0.5.0-e8571e">
  <img alt="MIT license" src="https://img.shields.io/badge/license-MIT-2f6f4f">
  <img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-3a6ea5">
  <img alt="Read-only tools" src="https://img.shields.io/badge/tools-read--only-555">
</p>

<p align="center">
  <a href="https://prod-pager.vercel.app"><b>Live site</b></a> ·
  <a href="https://prod-pager.vercel.app/case-study"><b>Case study</b></a> ·
  <a href="evidence/">Raw results</a> ·
  <a href="CONTRIBUTING.md">Contributing</a>
</p>

<p align="center">
  <a href="https://prod-pager.vercel.app">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="docs/img/hero-dark.png">
      <img alt="Pager's project page: an alert, the recent deploys it checked, the root cause with evidence ids, and a proposed rollback waiting for a human" src="docs/img/hero-light.png" width="820">
    </picture>
  </a>
</p>

When an alert fires, Pager reads metrics, logs, traces, deploy and code history, Kubernetes
and the database without write access, then writes an incident report: root cause, evidence
for and against each hypothesis, and a proposed fix that runs only after a person approves
it. Every claim cites a tool result by id (E1, E2, ...), and a validator rejects reports
that cite evidence that does not exist.

It takes alerts from Alertmanager, Grafana, Uptime Kuma, Zabbix and others, and posts reports
to chat, email and issue trackers. It was measured on a seven-service Go lab with 26
injectable faults whose root causes are known, scored offline, including how often a
proposed fix would have done harm.

## Results

Two low-cost models on 20 of the 26 faults: 77 injected incidents, 74 of which paged, each
investigated once by six configurations against the same live fault.

| Configuration | Right root cause, of 74 | Valid reports | Harmful fix | Mean cost per run |
|---|---:|---:|---:|---:|
| Claude Haiku 5.5, tool agent | **42 (57%)** | 65 | 2 | $0.016 |
| Claude Haiku 5.5, tool agent, no runbooks | 44 (59%) | 68 | 1 | $0.014 |
| GLM-5.3-flash, single prompt | 35 (47%) | 57 | 2 | $0.0006 |
| GLM-5.3-flash, tool agent | 14 (19%) | 39 | 2 | $0.009 |
| GLM-5.3-flash, tool agent, no runbooks | 10 (14%) | 42 | 0 | $0.009 |
| Claude Haiku 5.5, single prompt | 0 | 0 | – | $0.002 |

- **Haiku with tools named the right service and mechanism in 57% of incidents**
  (95% CI 45–67%). Runbooks made no measurable difference.
- **GLM scored higher with one prompt than with its tool loop**, 35 against 14, at about a
  fourteenth of the cost. Its tool loop hit a budget in 45 of 74 incidents.
- **Haiku's single prompt produced no valid report**: it wrote sentences into the citation
  fields, which take evidence ids only. In the tool loop the validator sent those reports
  back and the model fixed them.
- **Harmful fixes were rare**: 7 of 271 valid reports, six of them rollbacks of the decoy
  deploy.

The GLM tool loop's losses came mostly from the harness: the request-size cap counted
reasoning text that was never sent, and a run that hit a limit ended without a report.
After fixing both, GLM was re-run on one incident per fault, all three setups on the same
19 live incidents:

| Configuration | Right root cause, of 19 | Right fix | Harmful fix | Total cost |
|---|---:|---:|---:|---:|
| GLM-5.3-flash, single prompt | 10 | 10 | 1 | $0.0046 |
| GLM-5.3-flash, tool agent | 11 | 11 | 0 | $0.067 |
| GLM-5.3-flash, tool agent, no runbooks | 13 | 14 | 1 | $0.076 |

All 57 investigations finished with a report, where 55 of 74 GLM tool-loop runs had hit
a budget or the deadline before. On the lab side, 95 of 100 injected faults paged, with a
median detection time of 42 s.

Outside the lab, each run below used real alerts and deploys:

| Run | Outcome |
|---|---|
| Argo CD syncing a bad image tag from git | Named the bad commit and the last healthy revision to roll back to, through a read-only role; $0.0005 |
| `pager demo`: a broken pricing commit, a downstream failure and a decoy deploy | Named the commit, called checkout a downstream victim, left the decoy alone; $0.0007 |
| A poison message in a queue, from Alertmanager's own webhook | Named the worker, the message and the dead-letter fix; $0.0016 |

## How it works

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/arch-flow-dark.png">
    <img alt="Fault injected (26 faults plus decoys), SLO burn-rate alert, Pager investigates with read-only tools, cited report with citations checked, then scored against ground truth and sent for human approval before any rollback" src="docs/img/arch-flow-light.png" width="820">
  </picture>
</p>

Each benchmark incident resets the lab, starts load, injects a fault with decoy changes
nearby, waits for the real page, and runs every agent setup against the same live fault.
Ground truth is written only after the investigations finish.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/demo-dark.png">
    <img alt="A recorded investigation in five steps: the page fires, Pager looks around, two suspect deploys, the evidence picks one, and a cited report" src="docs/img/demo-light.png" width="820">
  </picture>
  <br/>
  <sub>A recorded investigation, replayed on the <a href="https://prod-pager.vercel.app/#example">live site</a>.</sub>
</p>

On your own systems, Pager connects to what you already run:

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/arch-stack-dark.png">
    <img alt="Alerts in from Alertmanager, Grafana, Uptime Kuma, Zabbix, PagerDuty, Opsgenie or Datadog go to pager serve, which reads metrics, logs, traces, Kubernetes, Argo CD, Postgres, Redis and code changes without writing, directly or through Grafana, and posts reports to chat, ntfy, email, issue trackers or PagerDuty" src="docs/img/arch-stack-light.png" width="820">
  </picture>
</p>

| Kind | Supported |
|---|---|
| Alerts in | Alertmanager, Grafana, Uptime Kuma, Zabbix, PagerDuty, Opsgenie, Datadog |
| Metrics | Prometheus, Thanos, Mimir, VictoriaMetrics |
| Logs | Loki, Elasticsearch, OpenSearch, VictoriaLogs |
| Traces | Tempo, Jaeger, Zipkin |
| Changes and runtime | Kubernetes, Argo CD, GitHub, GitLab and Gitea commits, Postgres, Redis |
| Reports out | Slack, Mattermost, Teams, Discord, ntfy, email, GitHub, GitLab, Gitea and Jira issues, PagerDuty notes |
| Models | OpenRouter, Anthropic, any OpenAI-compatible server |

Metrics, logs and traces can also be read through Grafana with one read-only token.

## Try it

```bash
python3 -m venv ~/.pager && ~/.pager/bin/pip install "git+https://github.com/kaushik-3009/prod-pager"
~/.pager/bin/pager demo
```

<p align="center">
  <img alt="pager demo in a terminal: eight tool calls with their results, then the root cause (the orders commit that broke pricing) and a proposed rollback waiting for approval" src="docs/img/pager-demo.png" width="820">
</p>

`pager demo` investigates an incident in a small fictional shop on your machine. The
container image works too: `docker build -t pager .` and `docker run --rm pager demo`. For
your own systems, start from [examples/pager.toml](examples/pager.toml) and run
`pager check --config pager.toml`.

---

Setup, the benchmark lab and development: [CONTRIBUTING.md](CONTRIBUTING.md). MIT licensed.

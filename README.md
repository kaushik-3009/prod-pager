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
  <a href="docs/RESULTS.md">Results</a> ·
  <a href="docs/DESIGN.md">Design</a> ·
  <a href="docs/EVIDENCE.md">Evidence ledger</a> ·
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

Alerts come in from Alertmanager, Grafana, Uptime Kuma, Zabbix and others; Pager reads the
common open-source stores, directly or through one Grafana token, and posts reports to
chat, email and issue trackers. `pager demo` shows a full investigation with nothing to
set up.

Pager was measured on a seven-service Go lab with 26 injectable faults whose root causes are
known, scored offline, including how often a proposed fix would have done harm. Each result
below cites an entry in the [evidence ledger](docs/EVIDENCE.md): commit, host, command,
sample size, raw archive and limits.

## Results

Two low-cost models on 20 of the 26 faults, 77 injected incidents, 74 of
which paged. Each of the 74 was investigated once by six configurations
against the same live fault ([details](docs/RESULTS.md), [E14](docs/EVIDENCE.md)):

| Configuration | Right root cause, of 74 | Valid reports | Harmful fix | Mean cost per run |
|---|---:|---:|---:|---:|
| Claude Haiku 5.5, tool agent | **42 (57%)** | 65 | 2 | $0.016 |
| Claude Haiku 5.5, tool agent, no runbooks | 44 (59%) | 68 | 1 | $0.014 |
| GLM-5.3-flash, single prompt | 35 (47%) | 57 | 2 | $0.0006 |
| GLM-5.3-flash, tool agent | 14 (19%) | 39 | 2 | $0.009 |
| GLM-5.3-flash, tool agent, no runbooks | 10 (14%) | 42 | 0 | $0.009 |
| Claude Haiku 5.5, single prompt | 0 | 0 | – | $0.002 |

- **Haiku with tools named the right service and mechanism in 57% of
  incidents** (95% CI 45–67%), 59% without runbooks. Runbooks made no
  measurable difference.
- **GLM scored higher with one prompt than with the tool loop**: 35 against 14,
  at about a fourteenth of the cost. Its tool loop hit a budget in 45 of 74
  incidents (25 on the 30-call limit, 20 on the 64 KiB request cap).
- **Haiku wrote sentences into citation fields.** The fields take evidence ids
  only, so the validator rejected the report. In the tool loop this happened
  in 69 of 74 incidents, and the model usually fixed it on retry. With a
  single prompt there is no retry, and none of the 74 runs produced a valid
  report.
- **Harmful fixes were rare**: 7 of 271 valid reports. Six rolled back the
  decoy deploy instead of fixing the fault; one restarted Redis, dropping
  sessions and the queue, when deleting the leaked keys would do. An earlier version of the
  scorer flagged 63, because it counted the correct rollback of a config
  change as harmful; see [RESULTS](docs/RESULTS.md#harmful-fixes).

### After the Phase 1 fixes (GLM only, 19 incidents)

The GLM tool loop's E14 losses traced mostly to the harness: the request-size
cap counted reasoning text the client never sent (42% of counted bytes), and a
run that hit any limit ended without a report ([ADR-0010](docs/adr/0010-forced-report-and-submission-rules.md)).
After fixing those, adding a metric-name lookup and stricter report fields,
GLM was re-run on one incident per fault (20 faults, 19 paged), all three
setups on the same live incidents ([E22, E24](docs/EVIDENCE.md)):

| Configuration | Right root cause, of 19 | Right fix | Harmful fix | Total cost |
|---|---:|---:|---:|---:|
| GLM-5.3-flash, single prompt | 10 | 10 | 1 | $0.0046 |
| GLM-5.3-flash, tool agent | 11 | 11 | 0 | $0.067 |
| GLM-5.3-flash, tool agent, no runbooks | 13 | 14 | 1 | $0.076 |

- **All 57 investigations finished with a report**; none hit a limit. In E14,
  55 of 74 GLM tool-loop runs ended on a budget or the deadline.
- **The tool loop no longer loses to the single prompt, but it does not
  measurably win either**: 11 against 10 on the same incidents (exact McNemar
  p = 1.0). Nineteen incidents cannot separate them.
- Scored with the current ground truth, in which an outside client that causes
  a fault is its root cause ([ADR-0004](docs/adr/0004-ground-truth-taxonomy.md)).
  Different incidents and provider from E14, so not directly comparable.

On the lab side, 95 of 100 valid injections paged, with a median detection
time of 42 s ([E7](docs/EVIDENCE.md)). The benchmark exposed one blind spot: a
gateway out of file descriptors fails in `accept()`, which no server metric
records. A synthetic edge probe fixed it; alert thresholds were not changed.

Limits: the lab is synthetic; each incident ran once, on one cloud host; the
study stopped at 77 of 100 planned incidents when the API account ran out of
credits; and 6 faults whose behaviour depends on the host were excluded. Total
model spend across all studies was $4.25 (E14, E24, E26–E28, E38, E39).

### Tried against the real software

Every integration was run against the real server before it was listed as working, and the
end-to-end runs used real alerts and deploys ([INTEGRATIONS.md](docs/INTEGRATIONS.md)):

| Run | Outcome | Evidence |
|---|---|---|
| Argo CD with its controller syncing from git; a bad image tag deployed | Named the bad commit and the last healthy revision to roll back to, through a read-only role; 4 model calls, $0.0005 | [E38](docs/EVIDENCE.md) |
| `pager demo`: a broken pricing commit, a downstream failure and a decoy deploy | Named the commit, called checkout a downstream victim, left the decoy alone; 6 model calls, $0.0007 | [E39](docs/EVIDENCE.md) |
| Poison message in the lab's queue, Alertmanager's real webhook | Named the worker, the message and the dead-letter fix; $0.0016 | [E26](docs/EVIDENCE.md) |
| A 3B local model (Ollama) on a CPU, same poison-message fault | No report in two runs of 25 and 40 minutes; this model is too small for the task | [E37](docs/EVIDENCE.md) |

Testing the integrations found three bugs, now fixed: the Loki level filter matched nothing
outside the lab (Loki writes levels in lowercase), `pager check` passed Mimir configs whose
every query would fail without a tenant, and the model timeout was too short for a local
model ([E35–E37](docs/EVIDENCE.md)).

## How it works

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/arch-flow-dark.png">
    <img alt="Fault injected (26 faults plus decoys), SLO burn-rate alert, Pager investigates with 16 read-only tools, cited report with citations checked, then scored against ground truth and sent for human approval before any rollback" src="docs/img/arch-flow-light.png" width="820">
  </picture>
</p>

Each incident resets the lab, starts load, injects a fault with decoy changes nearby, waits
for the real page, and runs every agent setup against the same live fault. Ground truth is
written only after the investigations finish. [DESIGN.md](docs/DESIGN.md) has the details
and [EXAMPLE.md](docs/EXAMPLE.md) follows one investigation from alert to score.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/demo-dark.png">
    <img alt="A recorded investigation in five steps: the page fires, Pager looks around, two suspect deploys, the evidence picks one, and a cited report. The evidence panel shows the two deploys it compared." src="docs/img/demo-light.png" width="820">
  </picture>
  <br/>
  <sub>A recorded investigation on GLM-5.3-flash, replayed on the <a href="https://prod-pager.vercel.app/#example">live site</a>.</sub>
</p>

Outside the lab, Pager connects to the tools a team already runs. Solid boxes were tested
against the real software; dashed ones follow the vendor's documentation and have not been
run against the live service yet:

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/arch-stack-dark.png">
    <img alt="Alerts in from Alertmanager, Grafana, Uptime Kuma, Zabbix, PagerDuty, Opsgenie or Datadog go to pager serve, which reads metrics (Prometheus, Thanos, Mimir, VictoriaMetrics), logs (Loki, Elasticsearch, OpenSearch, VictoriaLogs), traces, Kubernetes, Argo CD, Postgres, Redis and code changes without writing, directly or through Grafana, and posts reports to chat, ntfy, email, issue trackers or PagerDuty. Dashed items are built from vendor documentation and not yet run against the live service." src="docs/img/arch-stack-light.png" width="820">
  </picture>
</p>

| Kind | Tested against the real software | From documentation |
|---|---|---|
| Alerts in | Alertmanager, Grafana, Uptime Kuma, Zabbix | PagerDuty, Opsgenie, Datadog |
| Metrics, logs, traces | Prometheus, Thanos, Mimir (tenants), VictoriaMetrics; Loki, Elasticsearch, OpenSearch, VictoriaLogs; Tempo, Jaeger, Zipkin; any of these through Grafana | |
| Changes and runtime | Kubernetes (read-only role), Argo CD, GitLab and Gitea commits, Postgres, Redis | GitHub commits |
| Reports out | Mattermost (Slack format), ntfy, email, Gitea and GitLab issues | Slack, Teams, Discord, GitHub, Jira, PagerDuty notes |
| Models | OpenRouter, Anthropic, Ollama (runs; needs a capable model) | |

## Try it

```bash
python3 -m venv ~/.pager && ~/.pager/bin/pip install "git+https://github.com/kaushik-3009/prod-pager"
~/.pager/bin/pager demo        # a fictional shop's incident, investigated; no setup or key needed
```

Or build the container image (`pager` and `kubectl`, non-root) and run `docker run --rm pager demo`.
Without an API key the demo replays a recorded live run and says so. To point Pager at your
own system in five minutes, see [QUICKSTART.md](docs/QUICKSTART.md).

## Roadmap

Done: installable in minutes, by `pip`, container image or `pager demo` (E39), and the
integrations above (v0.5.0, E30–E38). Next, in order: a SECURITY file and working CI; two
incidents per fault to tell the tool loop and the single prompt apart; checking that a
recent change touches the failing path before blaming it; the vendor adapters run against
real accounts; approving a fix from Slack.

---

Setup, the benchmark lab and development: see [CONTRIBUTING.md](CONTRIBUTING.md).
MIT licensed. Third-party notices: [docs/THIRD_PARTY.md](docs/THIRD_PARTY.md).

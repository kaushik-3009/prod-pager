<h1 align="center">Pager</h1>

<p align="center">
  <b>An LLM on-call agent that shows its work, and the fault-injection benchmark used to measure it.</b>
</p>

<p align="center">
  <img alt="Version 0.5.0" src="https://img.shields.io/badge/version-0.5.0-e8571e">
  <img alt="MIT license" src="https://img.shields.io/badge/license-MIT-2f6f4f">
  <img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-3a6ea5">
  <img alt="Go lab" src="https://img.shields.io/badge/lab-Go-00add8">
  <img alt="Read-only tools" src="https://img.shields.io/badge/tools-read--only-555">
</p>

<p align="center">
  <a href="https://prod-pager.vercel.app"><b>Live site</b></a> ·
  <a href="https://prod-pager.vercel.app/case-study"><b>Case study</b></a> ·
  <a href="docs/RESULTS.md">Results</a> ·
  <a href="docs/DESIGN.md">Design</a> ·
  <a href="docs/EVIDENCE.md">Evidence ledger</a> ·
  <a href="docs/adr/README.md">Decisions</a>
</p>

<p align="center">
  <a href="https://prod-pager.vercel.app">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="docs/img/hero-dark.png">
      <img alt="Pager's project page: an alert, the recent deploys it checked, the root cause with evidence ids, and a proposed rollback waiting for a human" src="docs/img/hero-light.png" width="900">
    </picture>
  </a>
</p>

- **Measured on live faults, not a quiz:** 26 injectable faults with known root causes in a
  seven-service Go lab with metrics, logs, traces and SLO alerts; agents are scored offline
  against ground truth, including how often their proposed fix would have done harm.
- **Every number has a receipt:** each figure in this README links to an evidence entry with
  the commit, host, exact command, sample size, raw archive and limits.
- **Found and fixed harness bugs with data:** the agent's request-size limit counted reasoning
  text that was never sent, and runs that hit a limit ended with no report. Before the fix
  55 of 74 tool-loop runs hit a budget or the deadline; after it, all 38 finished.
- **Read-only by construction:** tools are on a reviewed allowlist, the database and Redis
  users cannot write, and a fix runs only after a human approves it.

When an alert fires, Pager investigates with read-only access to metrics,
logs, traces, deploy history, the database and runbooks, then writes a
structured incident report: root cause, evidence for and against each
hypothesis, and a proposed fix. Every claim in the report cites a tool result
by id, and a validator rejects citations that do not exist. A separate tool
lets a human approve a rollback before anything changes.

To measure it, the repo includes a seven-service Go lab with metrics, logs,
traces and SLO burn-rate alerts, 26 injectable faults with known root causes,
and an offline scorer.

## Try it

```bash
python3 -m venv ~/.pager && ~/.pager/bin/pip install "git+https://github.com/kaushik-3009/prod-pager"
~/.pager/bin/pager demo        # a fictional shop's incident, investigated; no setup, no key needed
```

Or `docker build -t pager .` and `docker run --rm pager demo`. Then point it at your own
system in five minutes: [QUICKSTART.md](docs/QUICKSTART.md).

## Results

Two low-cost models on 20 of the 26 faults, 77 injected incidents, 74 of
which paged. Each of the 74 was investigated once by six configurations
against the same live fault ([details](docs/RESULTS.md)):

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
time of 42 s. The benchmark exposed one blind spot: a gateway out of file
descriptors fails in `accept()`, which no server metric records. A synthetic
edge probe fixed it; alert thresholds were not changed.

Limits: the lab is synthetic; each incident ran once, on one cloud host; the
study stopped at 77 of 100 planned incidents when the API account ran out of
credits; and 6 faults whose behaviour depends on the host were excluded. Total
model spend across all studies was $4.25 (E14, E24, E26–E28, E38, E39).

## How it works

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/arch-flow-dark.png">
    <img alt="Fault injected (26 faults plus decoys), SLO burn-rate alert, Pager investigates with 16 read-only tools, cited report with citations checked, then scored against ground truth and sent for human approval before any rollback" src="docs/img/arch-flow-light.png" width="900">
  </picture>
</p>

In the lab, k6 drives load through seven Go services on Postgres and Redis,
observed by Prometheus, Loki and Tempo; `pagerbench` injects the fault,
`pageragent` investigates, and `pagerops` runs a rollback only after approval.

Each incident: reset the lab, start load, pass a health gate, inject a fault
(plus decoy changes), wait for the page, run every agent configuration against
the same live fault, revert. Ground truth is written only after the
investigations finish. See [DESIGN.md](docs/DESIGN.md), and
[EXAMPLE.md](docs/EXAMPLE.md) for one investigation from alert to score.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/demo-dark.png">
    <img alt="A recorded investigation in five steps: the page fires, Pager looks around, two suspect deploys, the evidence picks one, and a cited report. The evidence panel shows the two deploys it compared." src="docs/img/demo-light.png" width="900">
  </picture>
  <br/>
  <sub>A recorded investigation on GLM-5.3-flash, replayed on the <a href="https://prod-pager.vercel.app/#example">live site</a>.</sub>
</p>

## Run the benchmark lab

Requirements: Docker (Compose v2), Go 1.27, Python 3.12+, k6. The lab used
about 320 MiB idle and 360–440 MiB at 20 requests/s (E1, E2, measured before
the dataset grew to 2M orders), so it fits on an 8 GB laptop.

```bash
scripts/bootstrap.sh           # .venv with the project and dev tools
make up                        # build and start the lab
make faults                    # the 26 faults and their ground truth
make detect FAULTS=db-missing-index   # inject, wait for the page, revert
```

Run the agent on a fault (`make eval` uses OpenRouter unless `BACKEND=anthropic`):

```bash
export OPENROUTER_API_KEY=...
make eval FAULTS=flag-new-pricing BACKEND=openrouter MODEL=z-ai/glm-5.3-flash
make score RUN=runs/<timestamp>
make down
```

Compare configurations on the same incidents, with a spend cap:

```bash
.venv/bin/pagerbench run --faults all --agent llm --backend openrouter \
  --model z-ai/glm-5.3-flash --strategies tool_agent,single_prompt \
  --no-runbooks --max-cost-usd 1.00
```

Checks that need no lab or API key:

```bash
make test        # Python, Go and alert-rule unit tests
make lint
make typecheck
```

## Run Pager on your own system

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/arch-stack-dark.png">
    <img alt="Alerts in from Alertmanager, Grafana, Uptime Kuma, Zabbix, PagerDuty, Opsgenie or Datadog go to pager serve, which reads metrics (Prometheus, Thanos, Mimir, VictoriaMetrics), logs (Loki, Elasticsearch, OpenSearch, VictoriaLogs), traces, Kubernetes, Argo CD, Postgres, Redis and code changes without writing, directly or through Grafana, and posts reports to chat, ntfy, email, issue trackers or PagerDuty. Dashed items are built from vendor documentation and not yet run against the live service." src="docs/img/arch-stack-light.png" width="900">
  </picture>
</p>

Point Pager at your own metrics, logs, traces, Kubernetes, databases and code
host with one config file, directly or through one Grafana token, then send it
your alerts ([integrations](docs/INTEGRATIONS.md), each checked against the real
software unless marked otherwise):

```bash
pager check --config pager.toml        # a real query per source, and no write access (no model call)
pager serve --config pager.toml        # alert webhooks (Alertmanager, Grafana, Uptime Kuma, Zabbix, ...) on :8085
```

Only the tools whose sources you configure are offered to the model, secrets
come from environment variables, and any OpenAI-compatible endpoint works, so
a local model can keep everything inside your network. The model has to be
capable, though: a 3B model on a CPU produced no report in two runs
([E37](docs/EVIDENCE.md)). See [examples/lab.pager.toml](examples/lab.pager.toml);
one end-to-end run on a real Alertmanager webhook is recorded in [E26](docs/EVIDENCE.md).

## Roadmap

Planned, in order. Nothing here is done until it has a changelog entry and,
for any number, an evidence entry.

1. **Installable in minutes.** Done: a container image with `pager` and
   `kubectl`, `pip install` from the repository, `pager demo`, and a five-minute
   quickstart, each followed as written (E39). Publishing the image to ghcr.io
   waits on GitHub Actions, which has no runners on this account yet.
2. **Ready for outside contributors.** CONTRIBUTING and SECURITY files and
   working CI.
3. **A tighter accuracy answer.** Two incidents per fault on the current code,
   enough to tell the tool loop and the single prompt apart.
4. **Fewer harmful fixes.** Before blaming a recent deploy, check that it
   touches the failing path; then measure whether harmful fixes drop.
5. **Vendor adapters run live.** PagerDuty, Opsgenie, Datadog, Teams, Discord,
   GitHub and Jira tested against real accounts.
6. **Approve from chat.** Approve or reject a proposed fix from Slack.

## Repository

| Path | What |
|---|---|
| `sut/` | The seven Go services (one binary, seven roles) |
| `deploy/` | Compose file, Prometheus rules and tests, Alertmanager, Loki, Tempo, Postgres init |
| `bench/pagerbench/` | Fault catalogue, incident runner, scorer, CLI |
| `bench/pagerops/` | Approval-gated rollback tool |
| `agent/pageragent/` | The investigator: graph, tools, report schema, model clients |
| `runbooks/` | Generic per-alert runbooks the agent can read |
| `evidence/` | Raw results behind every number |
| `docs/` | [Results](docs/RESULTS.md), [design](docs/DESIGN.md), [evidence ledger](docs/EVIDENCE.md), [decisions](docs/adr/README.md) |
| `site/` | Static project page built from E14 data (`make site-data`, `make site`) |

MIT licensed. Third-party notices: [docs/THIRD_PARTY.md](docs/THIRD_PARTY.md).

# Pager

An LLM on-call agent, and the fault-injection benchmark used to measure it.

When an alert fires, Pager investigates with read-only access to metrics,
logs, traces, deploy history, the database and runbooks, then writes a
structured incident report: root cause, evidence for and against each
hypothesis, and a proposed fix. Every claim in the report cites a tool result
by id, and a validator rejects citations that do not exist. A separate tool
lets a human approve a rollback before anything changes.

To measure it, the repo includes a seven-service Go lab with metrics, logs,
traces and SLO burn-rate alerts, 26 injectable faults with known root causes,
and an offline scorer.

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

On the lab side, 95 of 100 valid injections paged, with a median detection
time of 42 s. The benchmark exposed one blind spot: a gateway out of file
descriptors fails in `accept()`, which no server metric records. A synthetic
edge probe fixed it; alert thresholds were not changed.

Limits: the lab is synthetic; each incident ran once, on one cloud host; the
study stopped at 77 of 100 planned incidents when the API account ran out of
credits; and 6 faults whose behaviour depends on the host were excluded. Total
model spend across all studies was $4.06.

## How it works

```
k6 load ─▶ 7 Go services ─▶ Prometheus / Loki / Tempo ─▶ SLO burn-rate alert
                ▲                                              │
     fault injected by pagerbench                              ▼
                                         pageragent: LLM ⇄ 14 read-only tools
                                                    │
                                     report with cited evidence (E1, E2, …)
                                                    │
                          scored offline against ground truth; optional
                          human-approved rollback via pagerops
```

Each incident: reset the lab, start load, pass a health gate, inject a fault
(plus decoy changes), wait for the page, run every agent configuration against
the same live fault, revert. Ground truth is written only after the
investigations finish. See [DESIGN.md](docs/DESIGN.md), and
[EXAMPLE.md](docs/EXAMPLE.md) for one investigation from alert to score.

## Quickstart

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

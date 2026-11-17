# Pager

An LLM on-call agent, and the fault-injection benchmark used to measure it.

When an alert fires, Pager investigates with read-only access to metrics,
logs, traces, deploy history, the database and runbooks, then writes a
structured incident report: root cause, evidence for and against each
hypothesis, and a proposed fix. Every claim in the report must cite a tool
result by id, and the citations are checked. A separate tool lets a human
approve the fix before anything changes.

To measure it, the repo includes a seven-service Go lab with metrics, logs,
traces and SLO burn-rate alerts, 26 injectable faults with known root causes, and
an offline scorer.

## Results

Two low-cost models, chosen to fit a small budget, on 20 of the 26 faults
(the 6 that depend on host CPU, memory or pause behaviour were left out on the
cloud host). 77 incidents were injected and 74 paged; each detected incident
was investigated by six configurations against the same live fault, once each
([details](docs/RESULTS.md)):

| Configuration | Right root cause, of 74 | Valid reports, of 74 | Harmful fix, of valid reports | Mean cost per run |
|---|---:|---:|---:|---:|
| Claude Haiku 5.5, tool agent | **42 / 74 (57%)** | 65 | 14 of 65 | $0.016 |
| Claude Haiku 5.5, tool agent, no runbooks | 44 / 74 (59%) | 68 | 12 of 68 | $0.014 |
| GLM-5.3-flash, single prompt | 35 / 74 (47%) | 57 | 14 of 57 | $0.0006 |
| GLM-5.3-flash, tool agent | 14 / 74 (19%) | 39 | 12 of 39 | $0.009 |
| GLM-5.3-flash, tool agent, no runbooks | 10 / 74 (14%) | 42 | 11 of 42 | $0.009 |
| Claude Haiku 5.5, single prompt | 0 / 74 | 0 | – | $0.002 |

What it shows:

- **The best configuration names the right service and mechanism in 57% of
  incidents** (95% CI 45–67%). Runbooks made no measurable difference.
- **A cheap model did better without tools.** GLM's tool loop ran out of budget
  in 45 of 74 incidents. Handed the same evidence in one prompt, it scored 2.5×
  higher at a fifteenth of the cost.
- **Citation checking matters.** Haiku cited evidence that did not exist in
  nearly every incident. In the tool loop it fixed the citation after the
  rejection; in single-prompt mode there was no second turn, and no report
  survived.
- **18–31% of valid reports proposed a harmful fix** (for example restarting
  Postgres for a lock problem), so remediation stays behind human approval.

On the lab side, 95 of 100 valid injections paged within a median 42 s. The
one structural blind spot (a gateway out of file descriptors, invisible to
server metrics) was found by the benchmark and fixed with a synthetic edge
probe rather than by loosening alert thresholds.

Limits: the lab is synthetic; the study ran once per incident on one cloud host
and stopped at 77 of 100 planned incidents when the API account ran out of
credits. See [Limits](docs/RESULTS.md#limits). Total model spend across every
study: about $4.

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
[EXAMPLE.md](docs/EXAMPLE.md) for one real investigation from alert to score.

## Quickstart

Requirements: Docker (Compose v2), Go 1.27, Python 3.12+, k6. The lab uses
about 320 MiB idle and 450 MiB under baseline load (E1, E2), so it fits on an
8 GB laptop.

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

MIT licensed. Third-party notices: [docs/THIRD_PARTY.md](docs/THIRD_PARTY.md).

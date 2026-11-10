# Pager

An AI on-call agent that investigates production alerts and proposes
human-approved fixes, together with the breakable microservice system and
benchmark used to measure it. Design: [docs/DESIGN.md](docs/DESIGN.md).
Continuing the work: [docs/handoff.md](docs/handoff.md).

Cloud setup: [docs/CLOUD.md](docs/CLOUD.md).

## Status
| Milestone | State |
|---|---|
| M1 system under test, observability, SLO alerts | done |
| M2 26 injectable faults, runner, detection measurement | done |
| M3 read-only agent producing an incident report | report/replay exit met with Morph; provider stability and diagnostic quality remain open (E11) |
| M4 scoring, baselines, ≥100 incidents | not started |
| M5 approval-gated remediation, durability demo | not started |
| M6 improvement loop | not started |

Every number lives in [docs/EVIDENCE.md](docs/EVIDENCE.md) with its command,
commit and limitations, and nothing is claimed without an entry. For example, the
last full regression paged on 25 of 26 faults (E9), and the one miss was then
recalibrated and paged 4 of 4 (E10). The live agent results are in E11: three valid Morph reports, two reaching the
budget limit; Darkbloom investigations failed. These small samples do not
establish general diagnostic accuracy.

Read the [measured report and blog](docs/M3_REPORT.md) or open the
[self-contained slide deck](docs/presentation.html). The report links every
attempt, including failed and undetected incidents, to its raw evidence.

## What is in the repo
- `sut/`: seven Go services (gateway, auth, orders, inventory, payments, worker,
  notifications) plus fake providers, backed by Postgres and Redis Streams.
- `deploy/`: Docker Compose with memory limits, Prometheus (multi-window
  burn-rate alerts), Alertmanager, Loki, Tempo, a blackbox edge probe, k6 load.
- `bench/`: `pagerbench`, the fault catalogue with ground truth, the incident
  runner and the detection CLI.
- `agent/`: `pageragent`, a LangGraph investigator with 14 read-only tools, a
  pydantic report schema and replayable transcripts.
- `runbooks/`, `docs/` (DESIGN, EVIDENCE, 14 ADRs, handoff), `evidence/`.

## Quickstart (Docker/OrbStack, Go ≥1.23, k6, Python 3.12)
```
python3 -m venv .venv && .venv/bin/pip install -e .
make up                  # build + start (~330 MiB idle); `make up-ui` adds Grafana :3000
make smoke               # request flow, metrics, cross-service trace, log correlation
make faults              # list the 26 faults and their ground truth
make detect FAULTS=db-missing-index REPS=1   # inject, wait for the page, revert
make down                # or `orb stop` to free all VM memory
```
Checks are separate targets: `make test-unit` (Go, Python, promtool rule tests),
`make test-agent` (no network, no Docker), `make test-integration`, `make lint`,
`make typecheck`.

The agent needs `OPENROUTER_API_KEY` (first model to test: `z-ai/glm-5.3-flash` via Relace, Morph as backup, ADR-0014) or `ANTHROPIC_API_KEY`. With one set:
```
.venv/bin/python -m pagerbench run --faults flag-new-pricing --agent llm --backend openrouter
```

The target machine is an 8 GB laptop, so the stack is sized small. Run one
long job at a time and `make down` afterwards.

Ports (localhost only): gateway 8080, Prometheus 9090, Alertmanager 9093,
Loki 3100, Tempo 3200, alert sink 8099.

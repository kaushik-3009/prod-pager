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
| M4 scoring, baselines, ≥100 incidents | scorer and paired campaign implemented; P2 stopped at a partial checkpoint, 100-attempt exit pending ([report](docs/M4_REPORT.md), [E14](docs/EVIDENCE.md#e14-two-observer-campaign-checkpoint-funding-stop-2026-11-11)) |
| M5 approval-gated remediation, durability demo | local guarded rollback and operator UI implemented; live recovery gate pending |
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

## Quickstart (Docker/OrbStack, Go 1.27.4, k6, Python 3.12, uv 0.13.5)

Run these commands from the repository root. The lab uses the checked-in Compose
configuration, load scripts and runbooks; installing its Python wheel alone does
not provide those resources.

```
scripts/bootstrap.sh     # frozen project + development dependencies
make up                  # build + start (~330 MiB idle); `make up-ui` adds Grafana :3000
make smoke               # request flow, metrics, cross-service trace, log correlation
make faults              # list the 26 faults and their ground truth
make detect FAULTS=db-missing-index REPS=1   # inject, wait for the page, revert
make down                # or `orb stop` to free all VM memory
```
Checks are separate targets: `make test-unit` (Go, Python, promtool rule tests),
`make test-agent` (no network, no Docker), `make test-integration`, `make lint`,
`make typecheck`.

Live investigations use `OPENROUTER_API_KEY` or `ANTHROPIC_API_KEY`. The paired release evaluation pins GLM-5.3-flash/Morph and Claude Haiku 5.5/Anthropic through OpenRouter. A single-model example:
```
.venv/bin/python -m pagerbench run --faults flag-new-pricing --agent llm --backend openrouter --providers morph
```

The target machine is an 8 GB laptop, so the stack is sized small. Run one
long job at a time and `make down` afterwards.

Ports (localhost only): gateway 8080, Prometheus 9090, Alertmanager 9093,
Loki 3100, Tempo 3200, alert sink 8099.

## Release workflows

- `make score RUNS="runs/example"`: deterministic offline scorecard.
- `make bench`: paid, paired 100-case portable campaign; see `pagerbench bench --help` for budgets and pilots.
- `make site-up` / `make site-down`: credential-free, non-root static demo on loopback port 8088.
- `pagerops --help`: separate local operator approval and rollback path; the investigator stays read-only.

The live campaign is a release gate, not a completed accuracy claim. See
[release status](docs/RELEASE_STATUS.md) for measured, pending and externally
blocked work. Public hosting requires deployment permissions; repository
visibility has not been changed.

The latest P2 checkpoint retained 77 injected physical attempts and 444
observer invocations; it did not complete the planned 100 attempts. These
partial outcomes do not support a general accuracy claim or provider ranking.

The [engineering write-up](docs/BLOG.md) explains the measured failures and
release fixes. [Portfolio copy](docs/PORTFOLIO.md) includes evidence-backed
project descriptions and resume bullets; pending measurements remain explicit.

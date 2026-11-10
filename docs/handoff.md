# Handoff

Written 2026-11-10 for an agent continuing this project. Read this, then
`AGENTS.md`, then `docs/DESIGN.md` (the plan) and `docs/EVIDENCE.md` (every
number we may claim). Everything below was true at the commit that added this
file.

## What Pager is
An AI on-call agent. When a production alert fires it investigates with
read-only observability tools and writes a structured incident report. In M5 it
proposes remediations that a human approves. It is evaluated against a
breakable microservice system (the SUT) with 26 injectable faults that each
have ground truth. The whole repo is a portfolio project, so rigor of evidence
matters more than feature count.

## Status
| Milestone | State |
|---|---|
| M1 SUT + observability + SLO alerts | done (E1–E6) |
| M2 fault library + runner + detection | done (E7–E10) |
| M3 read-only agent → report | **code complete; exit not met** (see below) |
| M4 scorer, baselines, ≥100 incidents | not started |
| M5 approval-gated actions, durability demo | not started |
| M6 improvement loop | not started |

## FIRST THING: run the OpenRouter model (GLM-5.3-flash) properly
Decided by the user on 2026-11-10 (ADR-0014). The code is done and unit-tested
with a mocked transport (8 tests). **It has never talked to the real API.** Treat
every claim about it as unverified until a live run says otherwise.

**Who runs it:** the user will have a separate agent execute this agenda with their own
key. The session that wrote the code did not run it and will not. Whoever runs it
owns the E11 entry and must keep the rules below.

Setup: `export OPENROUTER_API_KEY=...` (ask the user; never write it to a file or
commit it). Model `z-ai/glm-5.3-flash`, providers `relace` then `morph` with no
other fallbacks. Select with `--backend openrouter`.

Testing agenda, in order. Each step stops the chain if it fails; do not skip ahead.
1. **Smoke, 1 call.** `python -m pageragent investigate --backend openrouter --alerts <saved alerts.json> --out runs/or-smoke --incident-id smoke`. Confirm: HTTP 200, a tool call parses,
   the response names its provider (expect Relace) and `usage.cost_usd` is present.
   Fix translation bugs in `openrouter.py` and add a test for each.
2. **Provider failover check.** Re-run once with `--providers morph` to prove the
   backup works. Do not try to force a Relace outage; just confirm Morph answers.
3. **M3 exit with this model.** 3 hand-picked faults of different mechanisms,
   `pagerbench run --agent llm --backend openrouter`. Keep every
   transcript, including bad ones. Valid report required; wrong root cause is a
   legitimate result, not a failure of the step.
4. **Replay fixtures** from the real transcripts, then `make test-agent`.
5. **Evidence E11** (PENDING until step 3 completes): commit sha, command, model,
   provider per incident, tokens, measured `cost_usd` summed from run.json, wall
   time, and limitations.
6. **Only then M4 scale**, on the same incident set as every other model.

Rules so the result is honest ("no scam"):
- Pin and report the provider and quantization for every incident (Relace fp4,
  Morph fp8). If both appear, score and report them separately as well as pooled.
- Same prompt, tools, budgets (`Budget` defaults) and seeds as the other models.
  The model and backend are the only differences.
- Report all incidents run, including crashes, budget exhaustion and invalid
  reports. No cherry-picking, no reruns of failures unless the rerun is also
  reported with its reason.
- n is small at first (3). Say so; no rates from n=3, no confidence claims
  without intervals (M4/M6).
- Cost and latency come from `usage.cost_usd` and measured wall time, never from
  the listing prices in ADR-0014.
- Temperature is not pinned by this client. If variance matters, rerun the same
  incident several times and report the spread.
- Do not compare against Claude until a Claude run exists. Until then state only
  the GLM result.

### M3 exit, the immediate next step
Exit criterion: the agent produces a valid report for 3 hand-picked faults, and
replay tests are green. What exists: 14 read-only tools, the LangGraph loop,
the report schema, the CLI and a bench hook. 74 offline tests pass. What is
missing: **no real model run has happened**, because this machine has no
`ANTHROPIC_API_KEY` and `ant` is not installed.

To finish M3:
1. Export `OPENROUTER_API_KEY` (preferred, see above) or `ANTHROPIC_API_KEY` (ask the user; never write either to a file).
2. `make up`, then run, for example:
   `.venv/bin/python -u -m pagerbench run --faults flag-new-pricing,db-missing-index,queue-poison-message --reps 1 --seed 41 --agent llm --backend openrouter --out runs/m3-agent-<sha>`
   Pick faults with different mechanisms. Each run writes
   `incidents/<n>/agent/{transcript.jsonl,report.json,run.json}`.
3. Check that each report validates and that every cited `E<n>` exists (the
   graph enforces it). Do not hide a wrong answer; record it.
4. Copy 1–3 real transcripts into `agent/tests/fixtures/` and add replay tests
   using `ScriptedModel.from_transcript`. Add `make test-agent` output to the
   report.
5. Write evidence entry E11 (command, sha, model, tokens, cost from
   `usage` in run.json, result, limitations). Tick the M3 exit in DESIGN §12.
6. `make down`.

If the user cannot supply a key, M3 stays open and is marked PENDING. Do not
fabricate transcripts.

## Layout
```
sut/         Go. One binary, 7 roles (gateway, auth, orders, inventory,
             payments, worker, notifications) + fake providers
deploy/      compose.yaml (mem limits on everything), prometheus rules + promtool
             tests, alertmanager, loki, tempo, blackbox edge probe, postgres init
bench/       pagerbench: fault catalogue (faults/catalog.py), runner, stack
             reset, deploys/flags ledger, noise, CLI
agent/       pageragent: graph.py (loop), tools/ (14 read-only), schema.py,
             prompts.py, llm.py, registry.py, tests/
runbooks/    12 generic per-alert runbooks (must stay free of fault-specific
             terms; a test and grep check this)
docs/        DESIGN.md, EVIDENCE.md, ADR/0001–0013, this file
evidence/    committed raw outputs referenced from EVIDENCE.md
runs/        local run artifacts (git-ignored)
```

## Commands
| Task | Command |
|---|---|
| Python env | `.venv/bin/pip install -e .` (Python 3.12+; the venv is not committed) |
| Start / stop stack | `make up` / `make down` (`make nuke` also deletes volumes) |
| Unit tests (Go, Python, promtool) | `make test-unit` |
| Agent tests only | `make test-agent` |
| Lint, typecheck | `make lint`, `make typecheck` |
| Integration | `make test-integration` |
| List faults | `make faults` |
| Detection run | `make detect FAULTS=all REPS=1 SEED=1` or `python -m pagerbench run ...` |
| Summarize a run | `python -m pagerbench summarize runs/<dir>` |

Run checks separately and quote their real output. Go ≥1.23, Docker (OrbStack),
k6 and golangci-lint are required on the host.

## Hard constraints
- **The laptop has 8 GB RAM.** The user asked to keep OrbStack and memory use
  minimal. Do not add services casually, keep `mem_limit` on every container,
  keep Grafana opt-in (`make up-ui`), run `make down` after runs, run long jobs
  one at a time.
- **Never invent numbers.** Users, uptime, throughput, latency, accuracy, cost:
  every figure needs a `docs/EVIDENCE.md` entry (date, sha, hardware, command,
  input size, raw result, limitations). Work that needs missing infrastructure
  gets a local reproducible harness and a PENDING mark.
- **Process:** milestones end to end in order; small commits; ADR for each
  significant tradeoff; per-milestone report with what changed, test and
  benchmark output, limitations, evidence-backed resume bullets and the next
  most valuable measurement.
- **Invariants (DESIGN §6):** I1 agent tools are read-only; I2 cited evidence
  ids must exist; I3 the agent never sees ground truth (tested: it cannot import
  `pagerbench`; the DB role `pager_ro` is read-only); I7 budgets; I8 resume from
  checkpoints.
- **ADR-0011:** when a fault does not page, change the fault or the system,
  never the alert thresholds.

## Evidence so far (details in docs/EVIDENCE.md)
- E1–E6: M1 memory, baseline load, trace/log correlation, alert path, rule tests.
- E7: detect-n4, 104 incidents, 95/100 valid paged.
- E8: gateway-fd-limit 4/4 after the edge probe (ADR-0012).
- E9: 26-fault regression at `e3fc5a0`, 26/26 valid, 25/26 detected.
- E10: db-heavy-query recalibrated to 14 sessions, 4/4 detected.

## Known issues and traps
- **db-connection-hog is marginal** (E7 1/3, E9 1/1 at 235 s via the slow
  alert). Recalibrate the fault if it matters for M4.
- **Postgres headroom is tight:** db-heavy-query peaks at 40 of 45
  connections (E10). A decoy deploy needs a connection too; noise is
  best-effort so it will not error a run.
- **provider-slow's first alert is EdgeAvailabilityBurnSlow**, not in its
  expected list. Consider adding it to `faults/catalog.py` (the alert is
  legitimate, ADR-0012).
- **Tempo** can be OOM-killed replaying its WAL after an abrupt VM restart. Fix:
  remove the `pager_tempodata` volume and restart. Restart policies are set.
  Tempo search drops leading zeros of 128-bit trace ids; the tools re-pad to 32.
- **OrbStack can be stopped from outside.** Another Claude Code session in
  `~/Desktop/Projects/apply-agent` ran `compose down` and then stopped OrbStack
  several times and killed three sweeps. Check `docker ps` before trusting a
  long run, and ask the user to pause that session for runs over ~15 minutes.
- **Reset** must delete `{job="edge-probe"}` series and clear firing alerts;
  `stack.reset_alerting` does this. A reset timeout usually means a leaked alert.
- A full 26-fault sweep takes ~1.5 h at n=1; the 104-incident run took ~5.7 h.
- `mypy --strict` is the typecheck. A stale `.mypy_cache` once gave a false
  error; `rm -rf .mypy_cache` first.
- Committed alert thresholds are time-compressed 12× (ADR-0006), so "5 m" windows
  in rules mean 30 s of wall time, etc.

## Agent design in one paragraph
LangGraph StateGraph with a SQLite checkpointer. Nodes: llm, tools, nudge,
force, finish. Each tool result becomes evidence `E1..En`, printed in the
result. The report is the `submit_report` tool, validated by pydantic
(`schema.py`); mechanism and action type are closed enums so scoring is exact
match. Citations are verified against real evidence ids (3 attempts, then
status `failed`). Budgets (30 LLM calls, token caps) force a final best-guess
call and status `budget_exhausted`. Tool output is capped at 6,000 chars. Model
backends: Anthropic (`claude-opus-5-5`, effort medium, prompt caching, server-side
fallback) and OpenRouter (`z-ai/glm-5.3-flash`, ADR-0014).
See ADR-0007 and ADR-0013.

## Open decisions for the user
- API keys (OpenRouter, optionally Anthropic) and spend ceiling for M4 (100 incidents × 3 configs × 2 models).
- Whether a sibling "project A" durable-workflow engine exists (DESIGN §13);
  otherwise keep LangGraph.
- Demo video for M5 (acceptance is `make bench` plus a recorded demo).

## Next after M3
M4: scorer (exact-match mechanism and service, action tolerance per ADR-0010),
scorecard, single-prompt baseline, no-runbook ablation (`--no-runbooks` exists),
a second model, `make bench` over ≥100 incidents with confidence intervals. Use
the existing `results.jsonl` structure and extend it. Keep the detection stage
and the agent stage separable so a run can be re-scored without re-injecting.

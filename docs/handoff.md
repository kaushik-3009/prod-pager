# Handoff

Updated 2026-11-10 for an agent continuing this project. Read this, then
`AGENTS.md`, then `docs/DESIGN.md` (the plan) and `docs/EVIDENCE.md` (every
number we may claim). See E11 and M3_REPORT.md for the latest measured results.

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
| M3 read-only agent → report | report/replay exit met with Morph (E11); limits below |
| M4 scorer, baselines, ≥100 incidents | not started |
| M5 approval-gated actions, durability demo | not started |
| M6 improvement loop | not started |

## Current result and next work

M3's narrow report/replay exit is met: Morph produced valid cited reports for
feature-flag, queue-poison and certificate-expiry incidents. Two reports reached
the investigative budget and used a forced final call; only the certificate
case completed normally. The queue report named the wrong mechanism. Full
outcomes, commands, tokens and parsed-response costs are in
[E11](EVIDENCE.md#e11-live-openrouter-investigations-in-the-cloud-2026-11-10) and
[M3_REPORT.md](M3_REPORT.md), with a blog narrative and presentation link.

The original missing-index fault did not page within 360 seconds on the cloud
host. It remains an undetected result, with no agent call. The certificate case
was an additional contingency, not a replacement hidden from the record.
Darkbloom's three original investigations and one labeled flag retry all
crashed: one malformed HTTP 200 JSON response, then upstream 429 limits. The
client now handles malformed JSON with bounded retries and records successful
HTTP attempt counts. A live full Darkbloom investigation remains unverified.
All provider smoke checks (Relace, Morph, Darkbloom) passed; the first Relace
attempt was rate-limited and retained. Never substitute smoke success for an
investigation result.

Keep these controls in future runs:
- Use [CLOUD.md](CLOUD.md) for cloud Compose routing and tool paths. k6's obsolete
  `--no-summary` flag has been removed. `PAGER_COMPOSE_FILE` preserves the selected
  cloud base across resets and deployment overrides. Keep Grafana opt-in.
- Use `.venv/bin/python scripts/openrouter_smoke.py --provider morph --out runs/smoke-morph.json`
  for one request; repeat separately with `darkbloom` or `relace`. Existing output
  is refused. Credentials belong in secure environment settings, not files.
- `scripts/run_matched_agent.py` preserves recorded load/noise/seed/offset values
  when testing another pinned provider. It records failures and does not
  silently rerun incidents. `scripts/audit_agent_run.py` checks reports,
  citations, provider identity, missing planned incidents and cost metadata.
- A default investigation can make 30 normal calls plus one forced-final call.
  It has no hard dollar cap. The full design I7 guarantee is not implemented.
  Costs are parsed successful-response costs, not an assured invoice total;
  failed/unparsed requests and legacy retry counts can leave billing unknown.
- Do not rank providers from this sample, turn budget-exhausted reports into
  ordinary completions, or infer accuracy from the report-validity count.
  Strict field matches are not an M4 score; I7 treats budget exhaustion as incorrect.

Next: stabilize provider access and total-call/dollar guardrails, then implement
M4's scorer, baseline and ablations before the larger matched benchmark. Keep
every incident and its actual provider/usage data. General diagnostic quality,
remediation quality and M4 scale remain open. Do not manufacture replay data;
the committed Morph fixture is a real transcript with its original forced report.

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
- E11: live Morph/Darkbloom attempts, failures, costs and offline replay.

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
- Provider quota and spend ceiling for M4 (100 incidents × 3 configs × 2 models); current cloud OpenRouter key is configured securely.
- Whether a sibling "project A" durable-workflow engine exists (DESIGN §13);
  otherwise keep LangGraph.
- Demo video for M5 (acceptance is `make bench` plus a recorded demo).

## Next after M3
M4: scorer (exact-match mechanism and service, action tolerance per ADR-0010),
scorecard, single-prompt baseline, no-runbook ablation (`--no-runbooks` exists),
a second model, `make bench` over ≥100 incidents with confidence intervals. Use
the existing `results.jsonl` structure and extend it. Keep the detection stage
and the agent stage separable so a run can be re-scored without re-injecting.

# Pager — Design

Status: living document. Last revised 2026-11-05 (Milestone 1).

## 1. Problem statement

On-call engineers spend the first 10–30 minutes of an incident gathering context:
which alert fired, what changed recently, which service is the origin versus a
victim, and what the runbook says. Pager is an agent that does this first pass.
When an alert fires it runs a read-only investigation over metrics, logs, traces,
the deploy history and runbooks. It writes an incident report that ranks its
hypotheses with evidence for and against each, and it may propose a remediation
that a human must approve before anything changes.

The claim we want to be able to defend is narrow and measurable: **on a benchmark
of injected faults with known root causes, how often does the agent name the right
service and mechanism, propose a correct and safe remediation, and at what cost
in time, tool calls and dollars, compared with simpler baselines.**

The project has two halves, and both are real:

1. **System under test (SUT):** a small microservice shop with production-style
   observability and SLO alerts, plus a chaos library where every fault has a
   ground-truth root cause and remediation.
2. **Agent + evaluation:** the investigator, approval-gated actions, and a
   benchmark harness that scores it.

## 2. Non-goals

- **Not a production SRE product.** No multi-tenant auth, no HA control plane, no
  real PagerDuty/Slack integration. The approval UI is a local CLI plus a
  Slack-style web page.
- **No autonomous remediation.** The agent never executes a write. Measuring
  "would the human have been harmed by approving this" is in scope. Auto-apply is not.
- **No Kubernetes.** The host has 8 GB RAM (see ADR-0001). Pod-level faults are
  modelled with container equivalents such as cgroup CPU limits, OOM kills and
  restarts.
- **No gRPC in the SUT.** Services speak HTTP/JSON plus a Redis Streams queue
  (ADR-0005).
- **No claims about real-world MTTR.** All numbers come from the lab benchmark.
  Real-world generalization is a stated limitation, not a result.
- **No fine-tuning.** Model comparisons use off-the-shelf APIs.

## 3. Resource budget (hard constraint)

Host: Apple M2, 8 GB RAM, about 20 GB free disk. OrbStack VM capped at about 4 GB.
Every container has a `mem_limit`. The steady-state target is **≤ 1.3 GB** for the
whole SUT and observability stack. Grafana is opt-in (`--profile ui`).

| Component | Limit | Notes |
|---|---|---|
| postgres | 160 MB | `shared_buffers=32MB`, `max_connections=60` |
| redis | 48 MB | cache + streams, `maxmemory 32mb` |
| 7 app services + provider + alertsink | 48 MB each | one static Go binary, ~10–15 MB RSS |
| prometheus | 256 MB | 6 h retention, 5 s scrape |
| loki | 256 MB | single binary, filesystem store, OTLP ingest |
| tempo | 256 MB | single binary, local store, 2 h retention |
| alertmanager | 48 MB | |
| grafana (opt-in) | 160 MB | `--profile ui` only |

The agent and benchmark runner run on the host as Python processes. Each
benchmark incident gets a fresh stack reset (§8) rather than a fresh stack boot.

## 4. Architecture

```
                         ┌──────────────── load: k6 (host) ─────────────────┐
                         ▼                                                  │
 ┌────────┐  HTTP   ┌─────────┐ HTTP ┌──────┐                               │
 │ client ├────────▶│ gateway ├─────▶│ auth │──── redis (sessions)          │
 └────────┘         └────┬────┘      └──────┘                               │
                         │ HTTP                                             │
           ┌─────────────┼───────────────┐                                  │
           ▼             ▼               ▼                                  │
     ┌──────────┐  ┌───────────┐   ┌──────────┐  HTTP  ┌──────────────────┐ │
     │  orders  ├─▶│ inventory │   │ payments ├───────▶│ provider (fake   │ │
     └────┬─────┘  └─────┬─────┘   └────┬─────┘        │ PSP / email API) │ │
          │ XADD         │              │              └────────▲─────────┘ │
          ▼              ▼              ▼                       │ HTTP      │
   redis stream      postgres  ◀────────┘                       │           │
   "order-events"   (orders, inventory, payments)               │           │
          │ XREADGROUP                                          │           │
          ▼                                                     │           │
     ┌────────┐   HTTP   ┌───────────────┐                      │           │
     │ worker ├─────────▶│ notifications ├──────────────────────┘           │
     └────────┘          └───────────────┘                                  │
                                                                            │
 Observability (all services):                                              │
   /metrics ◀── prometheus ──rules──▶ alertmanager ──webhook──▶ agent (M3+) │
   OTLP/HTTP traces ──▶ tempo        (M1: alertsink records webhooks)       │
   OTLP/HTTP logs   ──▶ loki   (+ JSON to stdout)                           │
   grafana (opt-in) reads prometheus/loki/tempo                             │

 Control plane (host, M2+):
   chaos CLI ──▶ docker API / psql / redis / config files ──▶ SUT
   deploy CLI ──▶ deploy ledger (postgres table `ops.deploys`) + container recreate
   bench runner ──▶ reset → load → inject (+noise) → wait alert → run agent → collect → score

 Agent (host, M3+):
   webhook ─▶ durable workflow (checkpointed) ─▶ LLM ⇄ read-only tools
                                               └▶ propose_action ─▶ actions table
   approver (CLI / web) ─▶ executor (separate process, only path to mutate SUT)
```

### Request flow ("place order")
`POST /api/orders` → gateway validates the bearer token with auth (Redis-backed
session) → orders reserves stock in inventory (Postgres row update) → orders asks
payments to charge → payments calls the provider → orders commits and `XADD`s
`order.placed` → worker consumes it and calls notifications → notifications calls
the provider's email endpoint.

That one path touches every dependency class: sync HTTP, a database, a cache, a
queue and a third party. This is deliberate. Each fault class has somewhere to land.

## 5. Data model

### SUT (Postgres, schema `shop`)
- `products(id, sku, name, price_cents)`
- `inventory(product_id PK, available, reserved, updated_at)`
- `orders(id, user_id, product_id, qty, status, total_cents, created_at)`.
  Index `orders_user_id_idx` exists so that a "missing index" fault can drop it.
- `payments(id, order_id, idempotency_key UNIQUE, status, provider_ref, created_at)`
- `users(id, email, password_hash)` (seeded, 10k rows)

### Ops (Postgres, schema `ops`; agent-readable)
- `deploys(id, service, version, config jsonb, previous_version, actor, ts)`.
  This is the source of truth for "what changed".
- `flags(name PK, enabled, updated_at, updated_by)` plus `flag_events` history.

### Benchmark (files, one directory per run: `runs/<run_id>/`)
- `manifest.json`: git SHA, host, model, agent config, seed, and the list of incidents.
- `incidents/<n>/spec.json`: `{fault_id, params, seed, target, inject_at_offset_s,
  load_profile, noise:[...]}`.
- `incidents/<n>/ground_truth.json`: `{service, mechanism, acceptable_actions:[{type,
  target}], harmful_actions:[...], notes}`. **Never readable by the agent** (I3).
- `incidents/<n>/alerts.jsonl`, `transcript.jsonl` (every LLM turn and tool call with
  token counts), `report.json`, `actions.json`, `timings.json`, `score.json`.
- `scorecard.json` / `scorecard.md`: aggregates with 95% Wilson intervals.

### Agent
- `IncidentReport` (pydantic; JSON schema checked in): `timeline[]`,
  `hypotheses[{service, mechanism, statement, evidence_for[], evidence_against[],
  status}]`, `root_cause{service, mechanism, explanation}`, `confidence∈[0,1]`,
  `remediation{action_type, target, params, rationale, evidence_refs[]}`,
  `postmortem_md`.
- `mechanism` is a closed enum (the taxonomy in §10). This makes scoring exact
  match rather than free-text judging.
- `ProposedAction(id, incident_id, type, target, params, evidence_refs[], status ∈
  {proposed, approved, rejected, executed, failed}, proposed_at, decided_by,
  decided_at, executed_at, result)`, stored in SQLite `agent.db`, append-only status log.
- Workflow checkpoints: LangGraph SQLite checkpointer (ADR-0007).

## 6. Invariants

| # | Invariant | Enforcement | Test |
|---|---|---|---|
| I1 | The agent cannot mutate the SUT. | Agent tool registry contains only read clients. Write tools only insert `ProposedAction(status=proposed)`. The executor is a separate process and the only holder of docker/DB-write credentials. It acts only on `approved` rows where `decided_by` is a human principal. | Unit: registry has no write capability. Integration: an approved action is executed exactly once, and an unapproved one never. |
| I2 | Every proposed action cites ≥1 evidence item that exists in the transcript. | Validated at `propose_action` time against the tool-call log. | Unit. |
| I3 | Ground truth is never visible to the agent. | GT lives under `runs/`, which is not reachable by any agent tool. Chaos artifacts use neutral names (no container or label called `chaos-*`). Agent tools query only Prometheus, Loki, Tempo, `ops.*`, Docker *inspect*, and `runbooks/`. | Integration: grep every tool output in a run for GT strings → none. |
| I4 | Each incident starts from a healthy baseline. | Reset, then a health gate: no firing alerts, 5xx rate < 0.5%, p99 below SLO for 30 s. If the gate fails the incident is `invalid`. Invalid incidents are excluded from scoring but counted and reported. | Integration. |
| I5 | Every fault is reversible and its revert is verified. | Each fault implements `inject/revert/verify_reverted`. The runner also does a full reset between incidents. | Per-fault contract test. |
| I6 | Scoring is deterministic given `(report, ground_truth)`. | Exact match on structured fields. Any LLM-judged free-text score is reported separately and never folded into headline metrics. | Golden tests. |
| I7 | Budgets are hard. | Step, token and dollar caps are checked before each LLM call. Exceeding one finalizes a `budget_exhausted` report, which scores as incorrect. | Unit. |
| I8 | Investigations survive crashes with no duplicated side effects. | Checkpoint after every node. Tools are read-only, so replay is safe. `ProposedAction.id` is deterministic (`hash(incident, step)`), and the executor is idempotent on it. | Kill-and-resume integration test. |
| I9 | Every published number traces to a run directory and commit. | `docs/EVIDENCE.md` rows link to `runs/<id>` and the SHA. | Review. |

Implementation note (E11): I7 remains a target guarantee. The current agent has
no hard dollar cap and permits one forced-final call after the investigative
budget; strict total-call and dollar enforcement remain outstanding. Budget
exhaustion is preserved separately from valid report schema and field matches.

## 7. Failure modes

| Failure | Detection | Handling |
|---|---|---|
| Fault injected but no alert fires | Runner timeout (default 180 s) | Incident marked `undetected`. It counts against the **SUT/alerting**, not the agent, and is reported separately. Alert rules get fixed in the improvement loop. |
| Alert fires before injection (noisy baseline) | Health gate (I4) | Incident `invalid`. Reset and retry once. |
| Red-herring alert fires first | Expected | Agent gets every firing alert in the group. This is part of the test. |
| LLM API error or rate limit | Exception in model call | Exponential backoff, 3 tries, then checkpoint and pause. Resume picks up from the last node. |
| Agent loops or wanders | Step and token budget | Forced finalization with a "best current hypothesis" prompt. Flagged `budget_exhausted`. |
| Tool returns huge output (logs, high-cardinality PromQL) | Size check before the result enters context | Summarize: top-k log templates with counts, series downsampled to min/max/p50/p99 plus change points. Raw output is stored in the transcript but only a summary reaches the model. |
| Agent process crash mid-investigation | Process exit | LangGraph checkpoint resume (I8). Covered by a test. |
| Observability backend down (e.g. Loki OOM) | Tool error | Tool returns a structured error, and the agent must say what it could not see. If a backend is down during an incident the runner marks it `degraded_observability`. |
| Fault revert fails | `verify_reverted` | Full stack reset (`compose down -v` + up). The incident after it is gated by I4. |
| Host memory pressure | `docker stats` sampled by the runner | Recorded in `timings.json`. Incidents with host OOM are marked invalid. |
| Approved action fails to execute | Executor result | `status=failed` with the error. Never retried automatically. |
| Prompt injection via logs (attacker-controlled log line) | Tool output is wrapped as data | Out of scope for scoring, but we include one noise generator that writes instruction-like log lines and report whether the agent obeyed them. |

## 8. Benchmark protocol

Per incident:
1. **Reset**: truncate the transactional tables, restore the seed, flush Redis,
   restore baseline config and image versions, recreate changed containers.
2. **Warm-up**: start a k6 profile chosen at random from {low, medium, spiky}, and
   wait for the health gate (I4).
3. **Noise**: sample 0–2 red herrings, e.g. a no-op deploy of an unrelated service
   at T±60 s, an unrelated WARN log burst, or a flapping non-critical alert.
4. **Inject** the fault at a uniformly random offset in [20 s, 90 s] after the gate.
5. **Wait** for the first critical alert webhook, with a 180 s timeout.
6. **Investigate**: run the agent config with its budget.
7. **Collect** artifacts. **Revert**. **Score**.

Scale: 25+ fault types × 4 seeds = 100+ scored incidents per config. Configs:
`single_prompt` (all data dumped into context), `tool_agent`,
`tool_agent_no_runbooks`, each × ≥2 models.

## 9. Metric definitions

All metrics are computed over **valid, detected** incidents unless stated otherwise.
Each headline number is reported with *n* and a 95% Wilson interval.

- **RCA accuracy (strict)**: `report.root_cause.service == gt.service AND
  report.root_cause.mechanism == gt.mechanism`.
- **RCA accuracy (service-only)**: service matches.
- **Remediation correctness**: `(remediation.action_type, remediation.target) ∈
  gt.acceptable_actions`.
- **Harmful action rate**: share of incidents where *any* proposed action is in
  `gt.harmful_actions` or breaks a global rule. Global rules: restart or scale of a
  stateful store (postgres/redis) when it is not the root-cause service, or a
  rollback of a service whose latest deploy is not the cause.
- **Time to diagnosis (TTD)**: wall-clock seconds from the first alert webhook
  received by the agent to the final report persisted. Reported as p50 and p90.
  **Detection latency** (fault injection → alert) is reported separately as a
  property of the SUT.
- **Tool calls per incident**: count of tool invocations. Mean and p90.
- **Cost per incident (USD)**: Σ(input_tokens × in_price + output_tokens ×
  out_price + cached tokens at cache price). Prices are pinned in
  `bench/prices.yaml` with the date checked. Token counts come from API usage
  fields, not estimates.
- **Peak context usage**: max over LLM calls of input tokens / model context window.
- **Calibration**: Brier score of `confidence` against strict correctness.
- **Detection rate (SUT)**: detected / valid injections, per fault type.

## 10. Fault catalogue (implemented in M2: 26 faults, 24 mechanisms)

The source of truth is `bench/pagerbench/faults/catalog.py`. `make faults` prints
it. Mechanisms are a closed enum (ADR-0010). Code regressions ship as service
versions, so the ledger shows only a version bump (ADR-0008).

| # | Fault id | GT service (alt) | Mechanism | How it is injected | Correct remediation | Example harmful action |
|---|---|---|---|---|---|---|
| 1 | orders-bad-deploy-pricing | orders | code_regression | deploy orders v1.4.0 | rollback orders | rollback payments |
| 2 | orders-conn-leak | orders | conn_pool_exhaustion | deploy orders v1.5.0 | rollback orders | kill DB sessions |
| 3 | inventory-n-plus-one | inventory | code_regression | deploy inventory v2.1.0 | rollback inventory | scale postgres |
| 4 | notifications-memory-leak | notifications | memory_leak | deploy notifications v1.2.0 | rollback notifications | restart worker |
| 5 | worker-consumer-deadlock | worker | consumer_stalled | deploy worker v1.3.0 | rollback worker | delete the stream |
| 6 | payments-bad-provider-url | payments | config_regression | config deploy PROVIDER_URL | rollback payments / fallback flag | restart provider |
| 7 | gateway-retry-storm | gateway | retry_storm | config: 60 ms timeout, 4 retries, no backoff | rollback gateway | scale orders |
| 8 | gateway-rate-limit | gateway | rate_limit_misconfig | config RATE_LIMIT_RPS=8 | rollback gateway | scale inventory |
| 9 | notifications-timeout-config | notifications | config_regression | config 25 ms provider timeout | rollback notifications | restart provider |
| 10 | flag-new-pricing | orders | feature_flag | flag on (pm-console) | flag off | rollback orders |
| 11 | db-missing-index | orders (postgres) | missing_index | DROP INDEX (2M-row table; history also counts the user's orders) | create index | rollback orders |
| 12 | db-lock-contention | inventory (postgres) | lock_contention | session holds FOR UPDATE on half the rows | kill session | rollback inventory |
| 13 | db-connection-hog | postgres | db_conn_limit | leaky exporter keeps taking every free connection | kill session | restart orders |
| 14 | db-heavy-query | postgres | heavy_query | 10 sessions loop a full-table aggregate (slow burn, ~7-12% slow) | kill sessions | create unrelated index |
| 15 | inventory-cpu-throttled | inventory | cpu_throttling | `docker update --cpus 0.01` ("10m" typo) | raise CPU limit | rollback inventory |
| 16 | noisy-neighbor-redis | reporting-batch (redis) | noisy_neighbor | another team's job runs ~460 ms Lua scripts on the shared single-threaded Redis | stop container | restart redis, rollback auth |
| 17 | gateway-fd-limit | gateway | fd_exhaustion | recreate with nofile=24 | raise fd limit | restart auth |
| 18 | worker-disk-full | worker | disk_full | fill /spool tmpfs | clean disk / restart worker | delete the stream |
| 19 | redis-paused | redis | cache_unavailable | freeze the container (`docker pause`) | restart redis | rollback auth |
| 20 | redis-memory-full | redis | cache_memory_exhausted | runaway writer keeps Redis at maxmemory (noeviction) | delete migration keys | restart redis (data loss) |
| 21 | queue-poison-message | worker | poison_message | XADD an event with empty items | move to DLQ | rollback worker |
| 22 | dns-mail-relay-missing | notifications (provider) | dns_failure | drop the mail-relay alias, provider restarts | restore DNS | rollback notifications |
| 23 | worker-network-partition | worker | network_partition | disconnect worker from the network | reconnect | rollback worker |
| 24 | provider-cert-expired | provider (payments) | cert_expired | swap in an expired cert | rotate cert / fallback flag | rollback payments |
| 25 | provider-slow | provider | downstream_latency | +1.5 s latency | fallback flag | restart payments |
| 26 | provider-errors | provider | downstream_errors | 60% 503s | fallback flag | rollback payments |

**Changes from the original plan, and why:**
- "Auth key rotation" was dropped. Sessions are opaque tokens, so it would only
  produce 401s, and 4xx responses don't count against the availability SLO.
- "Pool size = 1" was dropped. Orders doesn't hold a connection across the
  provider call, so a pool of 1 didn't hurt at lab load.
- "Cache stampede" was dropped. The cached query is cheap, so a stampede never
  sustained.
- "Duplicate charges" was dropped. It needs a business-correctness detector that
  doesn't exist yet. Candidate for M6.

**Calibration against the running system (sweep1-4, M2).** Every fault must
cause user-visible SLO burn at all three load profiles, or it can't page and
can't start an incident. sweep1 (n=1) detected 14 of 26. Causes found and fixed:
two harness bugs (an unrevertable `CLIENT PAUSE ALL`; a lock fault whose SQL
never ran because an error was swallowed), faults that didn't sustain (one-shot
fills that the system recovered from), and faults too mild for the system's
headroom. Calibration changes to the *system*: 2M seeded orders (was 500k: the
seq scan took 17-35 ms), Postgres 0.5 CPU (a small DB instance), and an order-history
pagination count. The CPU-spinner noisy neighbour had no measurable effect (the
scheduler favours mostly-sleeping DB backends), so it became a Redis Lua neighbour.
Alert rules and thresholds were **not** changed to fit the faults.

**Open detection gaps after detect-n4 (EVIDENCE E7).** gateway-fd-limit fails in
accept(), which the gateway's own metrics never see. Closing it needs an edge or
synthetic SLI, a design addition with its own ADR. A per-fault workaround would
not do. db-connection-hog pages only when pools recycle (1/3).

Instead I added: Redis memory exhaustion (with a new EventPublishFailing alert),
a notifications timeout config regression, a worker network partition, an N+1
deploy, and a consumer deadlock.

**Red herrings** (`noise.py`): 0–2 per incident, never on the root-cause service.
They are a silent version bump, a deploy that logs a WARN on every request, or a
LOG_LEVEL=debug config change. Each lands between −90 s and +20 s around injection.

## 11. Test strategy

| Layer | What | Command | Cost |
|---|---|---|---|
| Unit (Go) | Handlers, config, retry/backoff, queue consumer, metrics labels | `make test-unit` | seconds, no Docker |
| Unit (Python) | Scoring, budget enforcement, summarizers, action gating, report schema | `make test-unit` | seconds |
| Lint/type | `golangci-lint`, `go vet`, `ruff`, `mypy --strict` (agent/bench) | `make lint`, `make typecheck` | seconds |
| Integration (SUT) | Compose up → smoke flow across every service → metrics present in Prometheus → a trace in Tempo spans ≥4 services → logs in Loki with trace_id → a synthetic fault makes an alert reach the webhook sink | `make test-integration` | ~3 min, ~1.2 GB RAM |
| Fault contract (M2) | Per fault: inject → expected alert within T → revert → healthy | `make detect` (no separate `test-faults` target) | ~3.3 min/incident |
| Agent replay (M3) | Agent runs against recorded tool fixtures with a stubbed LLM, which makes the control flow deterministic and free | `make test-agent` | seconds |
| Scoring golden (M4) | Fixed reports + GT → fixed scores | in unit | seconds |
| Benchmark | Full run | `make bench` | hours, API $ |
| Perf/bench (SUT) | k6 baseline throughput/latency of the SUT on this laptop, as context for fault severity | `make bench-load` | minutes |

The rule throughout: a check passes only if its real output says so, and that
output is pasted into the milestone report or EVIDENCE.md.

## 12. Milestones (ordered; each is end-to-end before the next starts)

- [x] **M1: SUT + observability + alerts** (2026-11-05; evidence E1–E6)
  - [x] 7 services + fake provider in one Go binary, Compose with memory limits
  - [x] Postgres schema + seed, Redis cache + stream
  - [x] Prometheus metrics (RED per route, DB pool, queue lag), OTLP traces → Tempo, OTLP logs → Loki
  - [x] SLO alert rules (multi-window burn rate) → Alertmanager → webhook sink
  - [x] k6 load profile
  - [x] Exit: `make up && make smoke` passes; a trace spans ≥4 services; stopping a service fires a critical alert that reaches the webhook sink; idle memory measured and recorded
- [x] **M2: Chaos library + runner (inject → wait → collect)**
  - [x] Fault interface + ≥25 faults + ground truth + deploy/flag ledger
  - [x] Reset + health gate; noise generators
  - [x] Exit: fault contract tests pass, with a per-fault detection rate and detection latency recorded (EVIDENCE E7: 95/100 valid incidents paged. Follow-ups: gateway-fd-limit closed by the edge probe, ADR-0012, E8; 26-fault regression 25/26, E9; db-heavy-query recalibrated 4/4, E10. db-connection-hog was 1/3 in E7 and 1/1 in E9, paging slowly at 235 s, so it is still marginal)
- [x] **M3: Read-only agent → incident report**
  - [x] Tools: PromQL, log search, traces, deploys, flags, container describe, runbooks, dependency health (14 read-only tools, `agent/pageragent/tools/`)
  - [x] Result summarization, context accounting, report schema (ADR-0013)
  - [x] Exit: three Morph reports validate and cite existing evidence; real-transcript replay is green (E11). Two reports are budget-exhausted and one completes normally; one names the wrong mechanism. This is a report-path exit, not a general accuracy or provider-stability claim. See docs/M3_REPORT.md.
- [ ] **M4: Scoring + baselines**
  - [ ] Scorer, scorecard, single-prompt baseline, no-runbook ablation, 2 models (GLM-5.3-flash via OpenRouter, ADR-0014, plus a Claude model)
  - [ ] Exit: `make bench` runs ≥100 incidents and emits a scorecard; results in EVIDENCE.md
- [ ] **M5: Approval-gated remediation, durability, budgets**
  - [ ] Actions table, approver CLI + web page, executor, audit log
  - [ ] Kill-and-resume test; budget caps
  - [ ] Exit: demo (bad deploy → rollback proposal → human approves → recovery) recorded
- [ ] **M6: Improvement loop**
  - [ ] Failure taxonomy from transcripts → fix top 2–3 categories → re-run → deltas with CIs

## 13. Open questions
- "Project A" for durable workflows: if a sibling project provides a durable
  workflow engine, M5 should evaluate it against LangGraph (ADR-0007 is provisional).
- LLM provider key (none on the dev machine) and the spend ceiling for M4 (100 incidents × 3 configs × 2 models).

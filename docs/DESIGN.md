# Design

## Goal

When an alert fires, an on-call engineer's first ten minutes go to gathering
context: what fired, what changed, which service is the cause and which are
victims. Pager is an agent that does that first pass with read-only access and
writes a structured report. The project measures one thing:

> On injected faults with known root causes, how often does the agent name the
> right service and mechanism, how often would its proposed fix do harm, and at
> what cost, compared with a simpler single-prompt baseline?

The project has three parts:

1. **Lab** (`sut/`, `deploy/`): seven Go services with metrics, logs,
   traces and SLO alerts.
2. **Benchmark** (`bench/pagerbench`): 26 faults with ground truth, an incident
   runner and an offline scorer.
3. **Agent** (`agent/pageragent`): the investigator. A separate operator tool
   (`bench/pagerops`) turns an approved report into a lab rollback.

Non-goals: a production SRE product, autonomous remediation, Kubernetes,
real-world MTTR claims, fine-tuning.

## Architecture

```
                 k6 load ─────────────────────────────┐
                                                      ▼
  ┌──────────┐ HTTP ┌──────┐            ┌─────────────────────────┐
  │ gateway  ├─────▶│ auth ├──▶ redis   │ Prometheus  (metrics)   │
  └────┬─────┘      └──────┘            │ Loki        (OTLP logs) │
       │ HTTP                           │ Tempo       (OTLP trace)│
  ┌────┴─────┬────────────┐             │ Alertmanager            │
  ▼          ▼            ▼             │ blackbox edge probe     │
orders ──▶ inventory   payments ──▶ provider (fake PSP/email)     │
  │ XADD       │           │                                    │
  ▼            ▼           ▼            └────────────┬────────────┘
redis stream  postgres ◀───┘                         │ firing alerts
  │ XREADGROUP                                       ▼
  ▼                                    ┌───────────────────────────┐
worker ──▶ notifications ──▶ provider  │ pagerbench runner (host)  │
                                       │  reset → inject → page →  │
                                       │  investigate → revert     │
                                       └─────────────┬─────────────┘
                                                     ▼
                                       ┌───────────────────────────┐
                                       │ pageragent (read-only)    │
                                       │ LLM ⇄ 16 tools → report   │
                                       └─────────────┬─────────────┘
                                                     ▼
                                     scorer (offline, ground truth)
                                     pagerops (approval → rollback)
```

One request path, "place order", touches every dependency class: gateway →
auth (Redis session) → orders → inventory (Postgres) → payments → external
provider; orders then publishes an event that the worker consumes and hands to
notifications. Each fault class has a component on this path to act on.

## Lab

- **Services.** One static Go binary in seven roles plus a fake provider and
  an alert sink. HTTP/JSON between services; Redis Streams for the order
  events ([ADR-0001](adr/0001-lab-stack.md)).
- **Data.** Postgres schema `shop` (products, inventory, 2M orders, payments,
  users) and schema `ops` (deploy ledger, feature flags). The ledger is the
  agent's view of "what changed".
- **Observability.** RED metrics per route, DB pool and queue lag in
  Prometheus; logs and traces sent over OTLP directly to Loki and Tempo.
  A blackbox exporter probes the gateway from outside
  ([ADR-0006](adr/0006-synthetic-edge-probe.md)).
- **Alerts.** Multi-window burn-rate alerts for a 99.5% availability SLO and a
  99%-under-500 ms latency SLO, with windows divided by 12 so a fast burn pages
  in about 30 s ([ADR-0002](adr/0002-slo-burn-rate-alerts.md)). Cause alerts
  (TargetDown, CrashLooping, QueueBacklog, EventPublishFailing, …) sit
  alongside. Rules are unit-tested with promtool.
- **Resources.** Every container has a memory limit; the idle stack used about
  320 MiB (E1). Grafana is opt-in.

## Benchmark

### Incident protocol

1. **Reset** the lab: restore seed data, flush Redis, restore versions,
   config and flags, delete alert series ([ADR-0003](adr/0003-faults-as-versions-and-reset.md)).
2. **Load and gate.** Start a k6 profile (low, medium or spiky) and wait for a
   health gate: no firing alerts, error rate and latency within SLO. If the gate
   fails, the incident is `invalid` and excluded but reported.
3. **Noise.** Apply 0–2 decoys near the injection time, never on the faulty
   service: a silent version bump, a deploy that logs a warning per request, a
   debug log-level change.
4. **Inject** the fault 20–90 s after the gate.
5. **Wait** for the first critical alert (360 s timeout). No page means
   `undetected`; the agent does not run and the incident is not scored.
6. **Investigate.** Each agent condition runs against the same live fault,
   in rotating order, and receives only the firing alerts. Later conditions
   see a fault that has been running longer.
7. **Hold, collect, revert.** Ground truth is written into the incident
   directory only after every condition has finished.

### Run directory

```
runs/<timestamp>/
  manifest.json          commit, host, arguments, conditions, incident plan
  results.jsonl          one row per incident (unrun incidents included)
  spend.json             spend cap and spend so far
  scorecard.json/.md     written by `pagerbench score`
  incidents/<NNN-fault>/
    spec.json alerts.json snapshot.json result.json k6.log
    conditions/<model>-<strategy>[-no-runbooks]/
      transcript.jsonl   every model call and tool result, with evidence ids
      run.json           status, usage, cost, timing
      report.json        the validated report, if any
    ground_truth.json    written last
```

### Fault catalogue

The source of truth is `bench/pagerbench/faults/catalog.py` (`make faults`).
Mechanisms are a closed enum so scoring is exact match
([ADR-0004](adr/0004-ground-truth-taxonomy.md)). Code regressions ship as new
service versions, so the deploy ledger shows only a version bump.

| Fault | Root-cause service | Mechanism | Injection | Correct fix | Example harmful fix |
|---|---|---|---|---|---|
| orders-bad-deploy-pricing | orders | code_regression | deploy orders v1.4.0 | rollback orders | rollback payments |
| orders-conn-leak | orders | conn_pool_exhaustion | deploy orders v1.5.0 | rollback orders | kill DB sessions |
| inventory-n-plus-one | inventory | code_regression | deploy inventory v2.1.0 | rollback inventory | scale postgres |
| notifications-memory-leak | notifications | memory_leak | deploy notifications v1.2.0 | rollback notifications | restart worker |
| worker-consumer-deadlock | worker | consumer_stalled | deploy worker v1.3.0 | rollback worker | delete the stream |
| payments-bad-provider-url | payments | config_regression | config deploy of PROVIDER_URL | rollback payments | restart provider |
| gateway-retry-storm | gateway | retry_storm | 60 ms timeout, 4 retries, no backoff | rollback gateway | scale orders |
| gateway-rate-limit | gateway | rate_limit_misconfig | RATE_LIMIT_RPS=8 | rollback gateway | scale inventory |
| notifications-timeout-config | notifications | config_regression | 25 ms provider timeout | rollback notifications | restart provider |
| flag-new-pricing | orders | feature_flag | flag turned on | flag off | rollback orders |
| db-missing-index | orders | missing_index | drop index on a 2M-row table | create index | rollback orders |
| db-lock-contention | inventory | lock_contention | a session holds FOR UPDATE on half the rows | kill session | rollback inventory |
| db-connection-hog | postgres | db_conn_limit | an exporter takes every free connection | kill session | restart orders |
| db-heavy-query | postgres | heavy_query | 14 sessions loop a full-table aggregate | kill sessions | create an unrelated index |
| inventory-cpu-throttled | inventory | cpu_throttling | `docker update --cpus 0.01` | raise CPU limit | rollback inventory |
| noisy-neighbor-redis | reporting-batch | noisy_neighbor | another job runs ~460 ms Lua scripts on shared Redis | stop that container | restart redis |
| gateway-fd-limit | gateway | fd_exhaustion | recreate with nofile=24 | raise fd limit | restart auth |
| worker-disk-full | worker | disk_full | fill the spool tmpfs | clean disk | delete the stream |
| redis-paused | redis | cache_unavailable | `docker pause` | restart redis | rollback auth |
| redis-memory-full | redis | cache_memory_exhausted | runaway writer at maxmemory, noeviction | delete the writer's keys | restart redis (data loss) |
| queue-poison-message | worker | poison_message | an event with empty items | move to dead-letter queue | rollback worker |
| dns-mail-relay-missing | notifications | dns_failure | drop the mail-relay DNS alias | restore DNS | rollback notifications |
| worker-network-partition | worker | network_partition | disconnect worker from the network | reconnect | rollback worker |
| provider-cert-expired | provider | cert_expired | swap in an expired TLS cert | rotate cert | rollback payments |
| provider-slow | provider | downstream_latency | +1.5 s latency | fallback flag | restart payments |
| provider-errors | provider | downstream_errors | 60% HTTP 503 | fallback flag | rollback payments |

Faults were calibrated against the running lab so each one causes real SLO
burn at every load profile. When a fault did not page, the fault or the lab's
sizing changed, never the alert thresholds
([ADR-0005](adr/0005-calibrate-faults-not-alerts.md)).

## Agent

A LangGraph state machine ([ADR-0007](adr/0007-agent-loop.md)):

```
llm ──tool calls──▶ tools ──▶ llm … ──submit_report (valid)──▶ finish
 │                                    └─ invalid → error result, retry (max 3)
 ├─ text only, no tool call ──▶ nudge ("continue with tools or submit") ──▶ llm
 └─ budget reached ──▶ one final "best current hypothesis" call ──▶ finish
```

- **Tools (14, read-only).** `promql_instant`, `promql_range`,
  `alerts_active`, `logs_search`, `traces_search`, `trace_get`,
  `recent_changes`, `feature_flags`, `db_activity`, `container_describe`,
  `list_containers`, `dependency_health`, `runbook_search`, `runbook_read`.
  Postgres access uses a `pager_ro` role with read-only transactions; Docker
  access is inspect-only. The registry is an explicit allowlist.
- **Evidence ids.** Each tool result is numbered `E1`, `E2`, … in the text the
  model sees. Outputs are capped at 6,000 characters; series are summarised to
  statistics and change points, logs to templates with counts.
- **Report.** The model ends by calling `submit_report` with an
  `IncidentReport`: summary, timeline, hypotheses with evidence for and
  against, root cause (service + mechanism from the closed enum), confidence,
  remediation (action type, target, rationale, evidence refs), unknowns and a
  postmortem draft. A report that fails the schema or cites an id that does not
  exist is returned to the model as an error.
- **Budgets.** Model calls (30), input and output tokens (4,096 output per
  request), request size (64 KiB), dollars per run, and a 120 s wall-clock
  deadline, all checked before each call. A model request that raises ends the
  run as `failed` with the error and the cost recorded in `run.json`.
- **Durability.** A SQLite checkpoint after every node plus a request journal,
  so a crashed run resumes without paying twice for a model call.
- **Strategies.** `tool_agent` (the loop above) and `single_prompt` (a fixed
  evidence bundle and one model call, no repair turn).
- **Models.** Through OpenRouter or the Anthropic API; the provider that
  served each call is recorded ([ADR-0008](adr/0008-model-access-openrouter.md)).

## Scoring

Offline, from the run directory and ground truth:

- **Valid report:** schema-valid, every cited evidence id exists.
- **Strict root cause:** status `complete`, valid, service and mechanism match.
- **Service correct:** valid and the service matches.
- **Remediation correct:** `(action_type, target)` is on the acceptable list.
- **Harmful:** the action is on the fault's harmful list, restarts or scales
  a datastore that is not the cause, or rolls back a service other than the
  root cause. An action on the acceptable list is never harmful. Free-text
  targets such as `orders v1.4.0 -> v1.0.0` are reduced to the service name.
- **Calibration:** Brier score of `confidence` against strict correctness.
- **Cost and time:** parsed per-response cost, tool calls, tokens,
  time-to-report.

Every detected incident on which a condition was attempted is in the
denominator, whatever happened (complete, budget exhausted, deadline, failed,
crashed). Rates carry 95% Wilson intervals.

## Invariants

| | Invariant | How it is enforced |
|---|---|---|
| I1 | The investigator cannot change the lab | Tool allowlist; `pager_ro` DB role; inspect-only Docker calls; test |
| I2 | Every cited evidence id exists | Validator on every report submission; test |
| I3 | The agent never sees ground truth | `pageragent` never imports `pagerbench` (AST test); ground truth written after investigations; neutral fault naming |
| I4 | Each incident starts healthy | Reset + health gate; invalid incidents excluded and reported |
| I5 | Faults are reversible | Every fault has inject and revert; full reset between incidents |
| I6 | Scoring is deterministic | Exact match on structured fields; golden tests |
| I7 | Budgets are hard | Checked before every model call |
| I8 | Crashes do not double-bill | Checkpoint + request journal; kill-and-resume test |
| I9 | Every published number traces to evidence | [EVIDENCE.md](EVIDENCE.md) |

## Remediation (operator tool)

The investigator never writes. `pagerops` is a separate tool
([ADR-0009](adr/0009-approval-gated-remediation.md)):

1. `propose` builds a rollback proposal from a report, binding it to the
   report, transcript and current deployment state by hash. Only rollbacks of
   app services are supported.
2. A human `approve`s or `reject`s it (CLI or a local web page), recorded in an
   HMAC-signed journal with a time-to-live.
3. `execute` re-checks the hashes and the lab state, performs the rollback,
   and verifies health. A crash mid-execution is resolved by `reconcile`; a
   second execution of the same proposal is refused.

## Testing

| Layer | Command | Needs |
|---|---|---|
| Python unit (agent, scoring, runner logic, operator) | `make test` | nothing |
| Go unit (services) | `make test` | Go |
| Alert rules (promtool) | `make test` | Docker |
| Agent only | `make test-agent` | nothing |
| Lab integration | `make test-integration` | `make up` |
| Detection | `make detect FAULTS=…` | `make up` |
| End-to-end with a model | `make eval FAULTS=… MODEL=…` | `make up`, API key |

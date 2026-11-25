# Results

Every number here comes from a raw file in `evidence/`, cited by its entry in
[EVIDENCE.md](EVIDENCE.md) (`E<n>`). Costs are summed from provider responses,
not invoices.

## Summary

| Question | Answer | n | Evidence |
|---|---|---|---|
| Do the lab's SLO alerts page on injected faults? | 95 of 100 valid injections paged; median 42 s | 100 | E7 |
| Can a blind spot be fixed without tuning thresholds? | `gateway-fd-limit` went from 0/3 to 4/4 after adding a synthetic edge probe | 4 | E7, E8 |
| How often does the best configuration name the right root cause? | 42 of 74 (57%, 95% CI 45–67%): Claude Haiku 5.5 as a tool agent | 74 | E14 |
| Does a cheap model need the tool loop? | No. GLM-5.3-flash scored 35/74 with one prompt and 14/74 with tools | 74 | E14 |
| After fixing the harness, does GLM's tool loop catch up? | It no longer loses: 11/19 with tools vs 10/19 with one prompt, all 57 runs finished; no measurable difference (p = 1.0) | 19 | E22, E24 |
| How often is the proposed fix harmful? | 7 of 271 valid reports, 6 of them rollbacks of a decoy deploy | 271 | E14, rescored |
| What did the study cost? | $3.73; $0.016 per Haiku tool-agent run, $0.0006 per GLM single prompt | 444 runs | E14 |

E14 is the main study. It was planned for 100 incidents and stopped after 77
when the OpenRouter account ran out of credits: of the other 23, one (case
077) was cancelled before injection and 22 never started. It used 20 of the 26
faults. The other 6 behave differently from host to host (CPU and memory
limits, `docker pause`, and `db-missing-index`, which did not page on the cloud
host) and were excluded.

## Setup

**Lab.** Seven Go services (gateway, auth, orders, inventory, payments, worker,
notifications), Postgres, Redis Streams and a fake external payment provider,
under Docker Compose. Prometheus, Loki, Tempo and Alertmanager collect metrics,
logs and traces. Alerts are multi-window SLO burn-rate alerts with windows
divided by 12, so an incident pages in about a minute
([ADR-0002](adr/0002-slo-burn-rate-alerts.md)). k6 generates load.

**Faults.** 26 faults with ground truth (service, mechanism, acceptable and
harmful fixes): bad deploys, config regressions, feature flags, database
locks, missing indexes and connection hogs, Redis pauses and memory limits,
CPU throttling, file-descriptor limits, network partitions, expired TLS
certificates and more. Each incident: reset the lab, start load, pass a health
gate, inject the fault plus 0–2 decoy changes such as a harmless deploy, wait
for the page, run the agent, revert. The catalogue is in
[DESIGN.md](DESIGN.md#fault-catalogue).

**Agent.** A LangGraph loop with 14 read-only tools in E14 (16 since Phase 1,
which added `metrics_list` and `queue_inspect`): PromQL, log search, trace
search, deploy and flag history, Postgres activity (read-only role), container
state, dependency health and per-alert runbooks. Each tool result gets an
evidence id (`E1`, `E2`, …). The report is a schema-checked tool call; a
report that cites an id that does not exist is rejected, and the model gets
three attempts. Budgets: 30 model calls, 120 s, a 64 KiB request cap and a
per-run dollar cap.

**Conditions** in E14, each run on the same live incident, two at a time, in
rotating order:

| Condition | What the model gets |
|---|---|
| Tool agent | The tool loop above, with runbooks |
| No runbooks | The tool loop without the runbook tools |
| Single prompt | A fixed evidence bundle (active alerts, dependency health, recent deploys and flag changes, error and latency ratios, logs and error traces of the alerting services, runbooks) and one call to submit a report, with no retry |

**Scoring** is offline, against ground truth the agent never sees:

- *Valid report*: schema-valid, and every cited evidence id exists.
- *Strict root cause*: the run ended `complete`, the report is valid, and both
  service and mechanism match ground truth.
- Every detected incident is in the denominator, including crashes, timeouts
  and budget exhaustion.

## Detection (no model involved)

| Run | Host | Incidents | Paged | Notes | Evidence |
|---|---|---|---|---|---|
| 26 faults × 4 | laptop | 100 valid | 95 (median 42.2 s, p90 124.5 s) | misses: `gateway-fd-limit` 0/3, `db-connection-hog` 1/3 | E7 |
| `gateway-fd-limit` after the edge probe | laptop | 4 | 4 | was 0/3 | E8 |
| 26 faults × 1 regression | laptop | 26 | 25 | `db-heavy-query` reached a 5.6% slow ratio against a 6% threshold | E9 |
| `db-heavy-query`, 10 → 14 DB sessions | laptop | 4 | 4 | the fault changed, the alert did not | E10 |
| E14 incidents | cloud | 77 | 74 (median 44.1 s, p90 122.2 s) | all 3 misses are `db-connection-hog` | E14 |

A process out of file descriptors fails in `accept()`, so no server-side
metric records the failure. A synthetic probe from outside the gateway fixed
it ([ADR-0006](adr/0006-synthetic-edge-probe.md)). When a fault did not page,
the fault was recalibrated and the alert thresholds were left alone
([ADR-0005](adr/0005-calibrate-faults-not-alerts.md)).

## Diagnosis: E14

Two models through OpenRouter: `anthropic/claude-haiku-5.5` (served by
Anthropic) and `z-ai/glm-5.3-flash` (served by Morph). 74 detected incidents ×
6 conditions = 444 investigations on one cloud host.

| Condition | Valid report | Strict root cause | 95% CI | Service correct | Mean cost |
|---|---:|---:|---|---:|---:|
| Haiku, tool agent | 65 | **42 (57%)** | 45–67% | 59 | $0.0161 |
| Haiku, no runbooks | 68 | **44 (59%)** | 48–70% | 61 | $0.0142 |
| Haiku, single prompt | 0 | 0 | 0–5% | 0 | $0.0019 |
| GLM, tool agent | 39 | 14 (19%) | 12–29% | 17 | $0.0090 |
| GLM, no runbooks | 42 | 10 (14%) | 8–23% | 13 | $0.0088 |
| GLM, single prompt | 57 | **35 (47%)** | 36–59% | 53 | $0.0006 |

Events from the transcripts, counted as incidents where the event happened at
least once:

| Event | Haiku tool | Haiku single | GLM tool | GLM single |
|---|---:|---:|---:|---:|
| Report rejected for text in a citation field | 69 | 71 | 3 | 10 |
| Run ended on the call or request-size budget | 5 | 0 | 45 | 0 |
| Run hit the 120 s deadline | 0 | 0 | 10 | 1 |
| Two or more PromQL queries returned no series | 51 | 0 | 71 | 0 |

### Findings

1. **Haiku with tools is the best configuration, at 57–59%.** Runbooks made no
   measurable difference (42 against 44 of 74).
2. **GLM's tool loop loses to its own single prompt** (14 against 35). In 45 of
   74 incidents the tool loop ran out of budget before submitting: 25 on the
   30-call limit and 20 on the 64 KiB request cap. A run that ends on the
   budget scores as wrong even when its forced final report is right; 10 such
   GLM tool-agent reports (18 without runbooks) named the right service and
   mechanism. Counting them would still leave the tool loop below the single
   prompt.
3. **Haiku put prose into citation fields.** Rejected entries were sentences
   such as "Inventory and payments show 0% errors" or annotated ids such as
   "E2: inventory 0% errors"; no rejected entry was a bare id that did not
   exist. In the tool loop the model sees the rejection and usually fixes it.
   With a single prompt there is no second turn: 71 of 74 runs failed on this
   and 2 on other schema errors.
4. **Agents guess metric names.** Most tool-agent runs issued PromQL queries
   that returned no series, for example `http_requests_total` where the lab
   exports `http_server_requests_total`. The single-prompt bundle uses the
   lab's recording rules directly.
5. **Harmful fixes were rare**: 7 of 271 valid reports (below).

### Harmful fixes

Harmful counts use the corrected scorer (E14, rescored). The scorer used during
the run marked any rollback as harmful unless the fault was a version deploy.
Config faults ship as config deploys and their listed fix is a rollback, so it
flagged correct fixes; it also flagged rollback targets written as free text
(`orders v1.4.0 -> v1.0.0`, `pager-redis-1`) and missed one that matched the
harmful list under a container name. It reported 63 harmful fixes; the
corrected scorer reports 7.

| Condition | Harmful, of valid reports |
|---|---:|
| Haiku, tool agent | 2 of 65 |
| Haiku, no runbooks | 1 of 68 |
| Haiku, single prompt | – (no valid reports) |
| GLM, tool agent | 2 of 39 |
| GLM, no runbooks | 0 of 42 |
| GLM, single prompt | 2 of 57 |

Six roll back the decoy deploy: inventory during `gateway-fd-limit` (twice)
and `redis-memory-full`, payments during `gateway-retry-storm` and
`queue-poison-message`, and worker during `db-lock-contention`. The seventh, a
GLM tool-agent report during `redis-memory-full`, restarts Redis
(`pager-redis-1`), which frees memory but drops all sessions and the queue;
the listed fix deletes the leaked keys.

## Phase 1: GLM after the harness fixes (E22, E24)

ADR-0010 changed four things in the agent harness: the size cap measures the
request actually sent, every limit ends in a forced report, citations and the
fix target must be bare identifiers, and a `metrics_list` tool lists real metric
names. GLM-5.3-flash (Relace) then investigated one incident per fault, all
three setups on the same live incident, one after another.

| Condition | Strict root cause | 95% CI | Right fix | Harmful | Mean calls | Cost |
|---|---:|---|---:|---:|---:|---:|
| Single prompt | 10/19 | 32–73% | 10 | 1 | 1.0 | $0.0046 |
| Tool agent | 11/19 | 36–77% | 11 | 0 | 15.5 | $0.0672 |
| Tool agent, no runbooks | 13/19 | 46–85% | 14 | 1 | 17.7 | $0.0763 |

- All 57 runs ended `complete`. No run reached a limit, so the forced report
  never fired. 14 of the 38 tool runs went past 25 model calls, where the
  "calls left" note appears, and all of them then submitted. Which change did
  the work (the note, the corrected size measure or the metric tool) is not
  separated by this study.
- Paired, the tool agent and the single prompt disagree on only 3 incidents
  (2 against 1). No runbooks against the single prompt: 5 against 2 on root
  cause, 4 against 0 on the fix (p = 0.45 and 0.125). The gate, "the tool
  loop beats the single prompt", is not met.
- Misses worth fixing, from the transcripts: no condition found the poison
  message (the agent has no queue tool); the two harmful proposals were both
  during `provider-slow`, both rolling back `notifications` after a decoy
  log-level change; one fault (`worker-consumer-deadlock`) did not page.
- Scored with the current ground truth (`--truth catalog`), required to pool
  the two halves. Tempo needed a fresh volume per fault on this host (E24).

## Smaller studies

| Study | Result | Evidence |
|---|---|---|
| First live runs, GLM-5.3-flash, 8 attempts | 3 valid reports from Morph; none from Darkbloom (HTTP 429, malformed JSON) | E11 |
| MiMo-v2.6-flash, 20 faults × 3 conditions | Tool agent and no-runbooks: all 40 runs hit the 120 s deadline. Single prompt: 3 valid reports, 1 strict | E16 |
| Liquid D1.1 as a report checker | Marked all 10 GLM reports "supported", including the 6 that failed strict scoring; removed | E16 |
| 60 s reserved for the final answer (MiMo) | 0 of 4 reports with or without the reserve; removed | E18 |
| Approval-gated rollback | Valid report, approval, executor killed mid-rollback, journal reconciled the action as executed, repeat request rejected, health gate passed after 170 s. One incident, automated approver | E17 |

## Limits

- **Synthetic lab.** Faults are injected into a small system with known
  answers.
- **One run per incident, one host per study.** Run-to-run and host-to-host
  variance are not measured. The confidence intervals treat incidents as
  independent, although each fault appears 2–5 times.
- **Partial study.** 77 of 100 planned incidents ran.
- **Budgets shape results.** The GLM tool agent's score depends on the 30-call,
  64 KiB and 120 s limits as much as on the model.
- **Providers.** Darkbloom's 429s and MiMo's latency dominated those runs; the
  provider is recorded per call.

## Total spend

$4.25 in parsed response costs: $4.06 across E11–E18 ($3.73 of it in E14),
$0.18 on 2026-11-18 (Phase 1 re-run, pilots and excluded runs; E24), $0.0034
for the three integration demonstrations (E26–E28) and $0.0005 for the Argo CD
demonstration (E38) and $0.0032 for the demo and quickstart checks (E39). The
local-model runs (E37) had no API cost.

## Next measurements

1. Re-run the GLM tool agent on the same 74 incidents with a larger request
   cap and a metric-catalogue tool, to test findings 2 and 4.
2. Fix the rollback rule in the scorer and re-score E14 from the archive.
3. Run the 23 incidents of E14 that did not run.
4. Repeat a 10-incident subset three times to measure run-to-run variance.

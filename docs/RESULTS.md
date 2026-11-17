# Results

Every number on this page comes from a raw scorecard or results file in
`evidence/`; the entry that holds it is cited as `E<n>` (see
[EVIDENCE.md](EVIDENCE.md)). Costs are parsed from provider responses, not
invoices.

## Summary

| Question | Answer | n | Evidence |
|---|---|---|---|
| Do the lab's SLO alerts page on injected faults? | 95 of 100 valid injections paged; median 42 s | 100 | E7 |
| Can a blind spot be fixed without tuning thresholds? | `gateway-fd-limit` went from 0/3 to 4/4 after adding a synthetic edge probe | 4 | E7, E8 |
| How often does the best agent name the right root cause? | 42 of 74 (57%, 95% CI 45–67%): Claude Haiku 5.5 as a tool agent | 74 | E14 |
| Does a cheap model need the tool loop? | No. GLM-5.3-flash scored 35/74 with one prompt and 14/74 with tools | 74 | E14 |
| How often is the proposed fix harmful? | 18–31% of valid reports, for every model and strategy | 39–68 | E14 |
| What did the paired 74-incident study cost? | $3.73 in total; $0.016 per Haiku tool-agent investigation, $0.0006 per GLM single prompt | 444 runs | E14 |

The 74-incident study (E14) is the main result. It is a partial run: it was
planned for 100 incidents and stopped after 77 when the OpenRouter account ran
out of credits. Of the remaining 23, 22 never started and one (case 077) was
cancelled before injection; none are counted as failures. The study used the
20 faults that behave the same on any Docker host; the 6 whose severity depends
on host CPU, memory or `docker pause` support were excluded.

## Setup

**Lab.** Seven Go services (gateway, auth, orders, inventory, payments, worker,
notifications), Postgres, Redis Streams, and a fake external payment provider,
under Docker Compose with memory limits. Prometheus, Loki, Tempo and
Alertmanager collect metrics, logs and traces. Alerts are multi-window SLO
burn-rate alerts, time-compressed 12× so an incident pages in under a minute
([ADR-0002](adr/0002-slo-burn-rate-alerts.md)). k6 generates load.

**Faults.** 26 faults with ground truth (service, mechanism, acceptable and
harmful remediations): bad deploys, config regressions, feature flags, DB
locks/missing indexes/connection hogs, Redis pauses and memory limits, CPU
throttling, file-descriptor limits, network partitions, expired TLS certs, and
more. Each incident: reset the lab, start load, pass a health gate, inject the
fault (plus 0–2 decoy changes such as a harmless deploy), wait for the page,
run the agent, revert. The full catalogue is in [DESIGN.md](DESIGN.md#fault-catalogue).

**Agent.** A LangGraph loop with 14 read-only tools: PromQL, log search, trace
search, deploy and flag history, Postgres activity (read-only role), container
state, dependency health, and generic per-alert runbooks. Each tool result gets
an evidence id (`E1`, `E2`, …). The final report is a schema-checked tool call;
a report that cites an evidence id that does not exist is rejected and the
model may retry. Budgets: 30 model calls, 120 s, a 64 KiB request-size cap and a
per-run dollar cap.

**Conditions** (E14), each run on the same live incident:

| Condition | What the model gets |
|---|---|
| Tool agent | The tool loop above, with runbooks |
| No runbooks | The tool loop without the runbook tools |
| Single prompt | A fixed evidence bundle (active alerts, dependency health, recent deploys and flag changes, error and latency ratios, logs and error traces of the alerting services, runbooks) and exactly one call to submit a report; no repair turn |

**Scoring** (offline, against ground truth the agent never sees):

- *Valid report*: schema-valid and every cited evidence id exists.
- *Strict root cause*: the run completed, the report is valid, and both the
  service and the mechanism match ground truth.
- *Harmful*: the proposed action is on the fault's harmful list, restarts or
  scales a datastore that is not the cause, or rolls back a service that was
  not deployed.
- Every detected incident is in the denominator, including crashes, timeouts
  and budget exhaustion.

## Detection (no model involved)

| Run | Host | Incidents | Paged | Notes | Evidence |
|---|---|---|---|---|---|
| 26 faults × 4 | laptop | 100 valid | 95 (median 42.2 s, p90 122.6 s) | misses: `gateway-fd-limit` 0/3, `db-connection-hog` 1/3 | E7 |
| `gateway-fd-limit` after the edge probe | laptop | 4 | 4 | was 0/3 | E8 |
| 26 faults × 1 regression | laptop | 26 | 25 | `db-heavy-query` sat at 5.6% slow requests, just under the 6% line | E9 |
| `db-heavy-query`, 10 → 14 DB sessions | laptop | 4 | 4 | the fault changed; the alert did not | E10 |
| E14 incidents | cloud | 77 | 74 (p50 44.1 s, p90 122.2 s) | all 3 misses are `db-connection-hog` | E14 |

The `gateway-fd-limit` miss was real: a process out of file descriptors fails in `accept()`, so no server-side
metric records the failure. A synthetic probe from outside fixed it
([ADR-0006](adr/0006-synthetic-edge-probe.md)). And when a fault did not page, the
fault was recalibrated, never the alert threshold
([ADR-0005](adr/0005-calibrate-faults-not-alerts.md)); tuning alerts to known
faults would be fitting the benchmark.

## Diagnosis: the 74-incident paired study (E14)

Two models through OpenRouter: `anthropic/claude-haiku-5.5` and
`z-ai/glm-5.3-flash` (served by Morph). 74 detected incidents × 6 conditions =
444 investigations on one cloud host.

| Condition | Valid report | Strict root cause | 95% CI | Service correct | Harmful (of valid) | Mean cost |
|---|---:|---:|---|---:|---:|---:|
| Haiku, tool agent | 65 | **42 (57%)** | 45–67% | 59 | 14 (22%) | $0.0161 |
| Haiku, no runbooks | 68 | **44 (59%)** | 48–70% | 61 | 12 (18%) | $0.0142 |
| Haiku, single prompt | 0 | 0 | 0–5% | 0 | – | $0.0019 |
| GLM, tool agent | 39 | 14 (19%) | 12–29% | 17 | 12 (31%) | $0.0090 |
| GLM, no runbooks | 42 | 10 (14%) | 8–23% | 13 | 11 (26%) | $0.0088 |
| GLM, single prompt | 57 | **35 (47%)** | 36–59% | 53 | 14 (25%) | $0.0006 |

What the failures were (counts of incidents where the event happened at least
once, from the transcripts):

| Event | Haiku tool | Haiku single | GLM tool | GLM single |
|---|---:|---:|---:|---:|
| Report rejected for citing an evidence id that does not exist | 69 | 71 | 3 | 10 |
| Run ended on the call or request-size budget | 5 | 0 | 45 | 0 |
| Run hit the 120 s deadline | 0 | 0 | 10 | 1 |
| Two or more PromQL queries returned no data | 51 | 0 | 71 | 0 |

### What this says

1. **Haiku with tools is the best configuration, at about 57%.** Runbooks made no
   measurable difference (42 vs 44 of 74; the intervals overlap almost entirely).
2. **GLM's tool loop loses to its own single prompt.** In 45 of 74 incidents the
   GLM tool agent ran out of call or request-size budget before submitting; it
   gathers evidence without converging. Given the same evidence in one prompt,
   it does better than twice as well, at a fifteenth of the cost.
3. **Haiku cites evidence that does not exist.** Almost every Haiku report is
   rejected at least once for invented evidence ids. In the tool loop the model
   sees the rejection and fixes it; with a single prompt there is no second turn,
   so none of the 74 produced a valid report. Without the citation check, those
reports would have been accepted with made-up evidence.
4. **Agents waste queries.** Most runs issue several PromQL queries that return
   no data (wrong metric or label names). A metric-catalogue tool or better tool
   descriptions is the next thing to try.
5. **Proposed fixes are often harmful.** Between a fifth and a third of valid
   reports propose an action on the fault's harmful list, such as restarting
   Postgres for a lock problem or rolling back a service that was not deployed.
   Remediation therefore stays behind human approval (see `pagerops`).

## Smaller studies

| Study | Result | Read it as | Evidence |
|---|---|---|---|
| First live runs, GLM-5.3-flash, 8 attempts | 3 valid reports (Morph); 0 from Darkbloom (HTTP 429, malformed JSON) | An end-to-end smoke test | E11 |
| MiMo-v2.6-flash, 20 faults × 3 conditions | Tool agent 0/20 and no runbooks 0/20, all 40 at the 120 s deadline; single prompt 3 valid, 1 strict | Provider latency against a 120 s deadline, not diagnosis quality | E16 |
| Liquid D1.1 as a report checker | Marked 10 of 10 GLM reports "supported", including the 6 that failed strict scoring | No signal; removed | E16 |
| 60 s reserved for the final answer (MiMo) | 0 of 4 reports with or without the reserve | No improvement; removed | E18 |
| Approval-gated rollback demo | Valid report → operator approval → executor killed on purpose mid-rollback → journal reconciled the action as executed → repeat request rejected → health gate passed after 170 s | A one-incident workflow demo, not a recovery-time claim | E17 |

## Limits

- **Synthetic lab.** Faults are injected into a small system with known
  answers; nothing here measures performance on a production system.
- **One host per study, one run per incident.** Variance across hosts and
  repeated runs is not measured.
- **Partial main study.** 77 of 100 planned incidents ran.
- **Budgets shape results.** The GLM tool agent's score is a statement about
  the 30-call, 64 KiB, 120 s budget as much as about the model.
- **Providers matter.** Throughput and errors from a provider (Darkbloom's 429s,
  MiMo's latency) can dominate a model comparison; provider is recorded per call.

## Total spend

$4.07 in parsed response costs across all studies, $3.73 of it in E14.

## Next measurements

1. Re-run the GLM tool agent with a larger request-size cap and a metric
   catalogue tool, on the same 74 incidents, to test finding 2 and 4.
2. Run the 23 incidents of E14 that did not run.
3. Repeat a 10-incident subset three times to measure run-to-run variance.

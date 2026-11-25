# Evidence ledger

Every number quoted elsewhere in this repo traces to an entry here. Hosts: **laptop** is an Apple M2 with 8 GB RAM, macOS (Darwin 27.0.0), OrbStack Docker 29.8.2 (VM 8 vCPU, about 4.0 GB); **cloud** is Linux x86_64 with 5 CPUs and 34,906,004 kB memory, rootless Docker 29.9.2 that does not enforce cgroup limits (E11 onward).
Raw archives are in `evidence/`, with a SHA-256 where one was recorded. Costs are summed from `usage.cost_usd` in parsed provider responses; failed requests can still be billed, so "unknown" requests keep their reservation.
Commands are as run at the entry's commit. Some (`make bench`, `pagerbench bench`, `scripts/*`) were removed in the November 2026 cleanup; check out that commit to rerun them. Write-ups marked "at tag `archive/product-0.2`" exist only at that tag.

## Lab baseline (laptop, 2026-11-05)

### E1. Idle memory of the full stack (2026-11-05)
- **Result:** 322 MiB summed over the 15 `pager-*` containers. In MiB: tempo 62.2, loki 69.7, prometheus 43.2, postgres 27.7, alertmanager 20.0, Go services 9.8-12.6 each, redis 6.5, alertsink 3.3.
- **Setup:** commit `f48b8d6`, laptop, Go 1.27.3, image `pager-sut:dev`; postgres 17.6, redis 7.4, prometheus v3.5.0, alertmanager v0.28.1, loki 3.5.3, tempo 2.8.2; Grafana off. Snapshot about 20 s after `make test-integration`, no load.
- **Command:**
```
docker stats --no-stream
```
- **Raw data:** none saved.
- **Limits:**
  - One snapshot. Cgroup memory includes page cache. Prometheus, Loki and Tempo grow with retention.

### E2. Memory under baseline load, 20 rps (2026-11-05)
- **Result:** stack total per sample was 401 / 360 / 404 / 426 / 422 / 442 MiB. Peak per container in MiB: loki 97.2, tempo 93.3, postgres 62.2, prometheus 56.6, alertmanager 27.0, Go services 12.6-16.3 each.
- **Setup:** commit `f48b8d6`, laptop; six samples 30 s apart during E3.
- **Command:**
```
docker stats --no-stream
```
- **Raw data:** [m1-docker-stats-under-load.txt](../evidence/m1-docker-stats-under-load.txt)
- **Limits:**
  - 3-minute window; Tempo, Loki and Prometheus keep growing on longer runs.

### E3. SUT latency at 20 rps (2026-11-05)
- **Result:** 3,651 requests (20.28 req/s), 0 failed (0.00%). `http_req_duration` avg 16.35 ms, p50 2.39 ms, p90 62.27 ms, p99 82.06 ms, max 661.68 ms.
- **Setup:** commit `f48b8d6`, laptop, k6 v1.5.0 on the host; constant 20 iterations/s for 3 min, 50 users; 60% GET products, 25% POST order (full saga), 15% GET orders; 500k seeded orders.
- **Command:**
```
k6 run -q -e RATE=20 -e DURATION=3m --summary-export evidence/m1-k6-20rps-3m.json loadgen/shop.js
```
- **Raw data:** [m1-k6-20rps-3m.json](../evidence/m1-k6-20rps-3m.json)
- **Limits:**
  - 20 rps is a chosen baseline, not a capacity limit. Client and server share the laptop.
  - Simulated provider latency (40 ms +/-50%, applied twice on the order path) dominates p90 and p99.

### E4. Alert path end to end (2026-11-05)
- **Result:** pass. After `docker compose stop inventory` under about 10 rps, the webhook sink received `TargetDown/inventory` and `ErrorBudgetBurnFast/gateway` (both critical) 40.2 s after the stop. `TargetDown/inventory` resolved 28.1 s after restart.
- **Setup:** commit `f48b8d6`, laptop, n=1. Windows are compressed 12x (ADR-0002).
- **Command:**
```
make test-integration
```
- **Raw data:** none saved.
- **Limits:**
  - n=1.

### E5. Trace and log correlation (2026-11-05)
- **Result:** pass. One `POST /api/orders` produced one Tempo trace across 8 services (gateway, auth, inventory, orders, payments, provider, worker, notifications), including the Redis stream hop. Loki returned 2 log lines (orders, worker) by trace_id.
- **Setup:** commit `f48b8d6`, laptop, 100% sampling, one trace per run.
- **Command:**
```
make smoke
```
- **Raw data:** none saved.
- **Limits:**
  - Functional check on one trace.

### E6. Alert rule unit tests (2026-11-05)
- **Result:** `SUCCESS`, 6 test groups. Lowering the fast-burn threshold from 14.4x to 1x makes the suite fail.
- **Setup:** commit `f48b8d6`.
- **Command:**
```
make test-rules
```
- **Raw data:** none saved.
- **Limits:**
  - Tests the rule expressions only.

## Detection runs (laptop, 2026-11-05 to 2026-11-07)

### E7. Per-fault detection rate and latency, n=4 (2026-11-05)
- **Result:** 26 faults x 4 reps = 104 incidents: 100 valid, 3 invalid (health gate), 1 harness error. 95 of 100 valid incidents paged a critical alert within 360 s. Detection latency over those 95: median 42.2 s, p90 124.5 s (nearest rank, as in E14), max 329.7 s. 24 of 26 faults were detected in every valid rep. The first alert was in the fault's expected list for 91 of 95; the other 4 were queue-poison-message paging `TargetDown/worker` (the list was since corrected).

| Fault | Valid incidents detected | Why |
|---|---|---|
| `gateway-fd-limit` | 0/3 (a separate sweep got 2/2) | Requests that fail in `accept()` never reach gateway metrics; `up` flaps, so TargetDown never completes. Led to ADR-0006. |
| `db-connection-hog` | 1/3 (217 s), plus 1 error | App pools already hold connections; impact shows only when they recycle. One miss paged `ErrorBudgetBurnSlow/orders` after the 360 s timeout. |

- **Setup:** commit `35bbfe4` (`git_dirty: false`), laptop, Postgres 0.5 CPU, 2,000,000 seeded orders (ADR-0005), detection timeout 360 s, seed 21, 112 noise events, about 5.7 h wall time. The 3 invalid incidents (#42, #80, #91) failed the gate with "no traffic at gateway"; the error (#10) was a decoy deploy that could not write its ledger row while the hog held every Postgres slot.
- **Command:**
```
.venv/bin/python -u -m pagerbench run --faults all --reps 4 --seed 21 --hold 10 --out runs/detect-n4-35bbfe4
python -m pagerbench summarize runs/detect-n4-35bbfe4
```
- **Raw data:** [summary](../evidence/m2-detect-n4-35bbfe4.summary.md), [results](../evidence/m2-detect-n4-35bbfe4.results.jsonl), [manifest](../evidence/m2-detect-n4-35bbfe4.manifest.json)
- **Limits:**
  - n=4 per fault on one laptop.

### E8. gateway-fd-limit after adding the edge probe, n=4 (2026-11-06)
- **Result:** 4/4 valid, 4/4 detected, latency 30.1 / 34.2 / 36.2 / 40.2 s, first alert `EdgeAvailabilityBurnFast/gateway` in all 4. Before the probe: 0/3 (E7).
- **Setup:** commit `93aaac0` (`git_dirty: false`), laptop, seed 23, loads low/high/medium/low. Probe from ADR-0006 (`7341964`); the error-ratio rule emits 0 instead of no series (`3697bc7`), and `make test-rules` passes 8 groups.
- **Command:**
```
.venv/bin/python -u -m pagerbench run --faults gateway-fd-limit --reps 4 --seed 23 --hold 10 --out runs/fdlimit-n4b-93aaac0
```
- **Raw data:** [summary](../evidence/m3-fdlimit-n4-93aaac0.summary.md), [results](../evidence/m3-fdlimit-n4-93aaac0.results.jsonl)
- **Limits:**
  - n=4, one fault.
  - Earlier attempt `runs/fdlimit-n4-7341964` (2/2 detected, 2 errors) is not counted: reset left probe series that leaked into the next incident (fixed in `3697bc7`). Three 26-fault regression attempts were cut off when OrbStack was stopped by another project; E9 is the completed run.

### E9. 26-fault regression after the alerting change, n=1 per fault (2026-11-07)
- **Result:** 26/26 valid, 25/26 detected, 0 errors, 0 invalid. `gateway-fd-limit` was detected in 30 s via `EdgeAvailabilityBurnFast`. `db-heavy-query` was not detected within 360 s (E7: 4/4, 88-183 s): gateway slow ratio was 5.57% against a 6% threshold, with a 0% error ratio. `provider-slow`'s first alert changed to `EdgeAvailabilityBurnSlow/gateway` (E7: `ErrorBudgetBurnSlow/payments`), which is not in its expected list.
- **Setup:** commit `e3fc5a0` (`git_dirty: false`), laptop (Mac14,2), seed 31, 08:32-about 10:00 UTC, same compose memory limits as E7.
- **Command:**
```
.venv/bin/python -u -m pagerbench run --faults all --reps 1 --seed 31 --hold 10 --out runs/regress-26x1-e3fc5a0
```
- **Raw data:** `evidence/m3-regress-26x1-e3fc5a0.{summary.md,results.jsonl,manifest.json}`
- **Limits:**
  - n=1 per fault, one seed. The `db-heavy-query` slow ratio (5.57%) was read from Prometheus during the run and is not in the saved files.

### E10. db-heavy-query after recalibration, n=4 (2026-11-07)
- **Result:** 4/4 valid, 4/4 detected, latency 78.4 / 84.3 / 108.4 / 142.5 s, first alert `LatencyBudgetBurnSlow/gateway` each time. Gateway slow ratio 10.7%, 22.3%, 16.0%, 22.9% (E9 miss: 5.6%). At high load orders and payments also showed about 10.5% errors.
- **Setup:** commit `ebe9017` (`git_dirty: false`), laptop, seed 37, loads low/high/low/medium. The change raises the fault from 10 to 14 concurrent `bi-dashboard-refresh` sessions; alerts untouched (ADR-0005).
- **Command:**
```
.venv/bin/python -u -m pagerbench run --faults db-heavy-query --reps 4 --seed 37 --hold 10 --out runs/heavy-n4-ebe9017
```
- **Raw data:** `evidence/m3-heavy-n4-ebe9017.{summary.md,results.jsonl,pgconns.log}`
- **Limits:**
  - Postgres client backends peaked at 40 of `max_connections=45` (pgconns log); a decoy deploy could exhaust connections. "Too many clients" errors: 0.
  - The gateway slow ratios were read from Prometheus during the run and are not in the saved files.
  - n=4; other faults not rerun.

## Live model runs (cloud, 2026-11-10 onward)

### E11. First live OpenRouter investigations (2026-11-10)
- **Result:** eight attempts, seven detected, one undetected. Three valid cited reports, all Morph; two matched service and mechanism and one had the wrong mechanism (queue: reported `worker/consumer_stalled`, truth `worker/poison_message`). The flag match ended `budget_exhausted`, so under the E14 rule only the certificate case is strict. Darkbloom produced no report in four attempts.

| Provider | Fault | Detection | Agent status | Valid report | Strict match | Parsed responses | Parsed USD |
|---|---|---|---|---|---|---|---|
| Morph | flag-new-pricing | detected | budget_exhausted | yes | yes | 31 | 0.00602007120 |
| Morph | queue-poison-message | detected | budget_exhausted | yes | no | 31 | 0.00974128518 |
| Morph | db-missing-index | undetected | not run: no page | no | n/a | 0 | n/a |
| Morph | provider-cert-expired | detected | complete | yes | yes | 13 | 0.00417442608 |
| Darkbloom | flag-new-pricing | detected | crashed | no | n/a | 1 | 0.0002018214 |
| Darkbloom | queue-poison-message | detected | crashed | no | n/a | 3 | 0.00025983837 |
| Darkbloom | provider-cert-expired | detected | crashed | no | n/a | 8 | 0.00029727918 |
| Darkbloom | flag-new-pricing (retry) | detected | crashed | no | n/a | 0 | n/a |

  Morph investigation wall times were 43.3, 122.1 and 124.6 s (flag, queue, certificate); detection latencies 63.1, 38.1 and 31.2 s.
- **Setup:** model `z-ai/glm-5.3-flash` via OpenRouter, providers pinned separately to Morph and Darkbloom (Relace in tool-call smokes only); cloud host, Python 3.12.14, Go 1.27.3, k6 0.54.0. Commits: Morph run `bd38808d22daeb0f540221cb3de808d6196f051a`, Morph certificate case `af2abbe554a3f757286be892c13af06595738e81` (dirty), Darkbloom run `4bfca8143712cee0e538e70617439593180eea53`; the retry's SHA is in the summary. Seed 41, hold 20 s, detection timeout 360 s, 30 investigative calls, 1,500,000 input and 120,000 output tokens, 3 HTTP attempts per call (180 s, backoff from 2 s). `provider-cert-expired` was appended as an extra case. Checks: `make test-unit` 87 Python tests passed; `make test-agent` 80 passed.
- **Command:**
```bash
export PATH=/workspace/.tools/go/bin:/workspace/.tools/k6-v0.54.0-linux-amd64:$PATH
export PAGER_COMPOSE_FILE=/workspace/prod-pager/runtime/cloud-base.json
.venv/bin/python -u /workspace/environment-setup/run-bench.py run --faults flag-new-pricing,db-missing-index,queue-poison-message --reps 1 --seed 41 --agent llm --backend openrouter --providers morph --out runs/cloud-m3-morph
.venv/bin/python -u scripts/run_matched_agent.py --manifest runs/cloud-m3-morph/manifest.json --only provider-cert-expired --append-fault provider-cert-expired --provider morph --out runs/cloud-m3-morph-tls
.venv/bin/python -u scripts/run_matched_agent.py --manifest runs/cloud-m3-morph/manifest.json --only flag-new-pricing,queue-poison-message,provider-cert-expired --append-fault provider-cert-expired --provider darkbloom --out runs/cloud-m3-darkbloom
.venv/bin/python -u scripts/run_matched_agent.py --manifest runs/cloud-m3-morph/manifest.json --only flag-new-pricing --provider darkbloom --out runs/cloud-m3-darkbloom-flag-retry
```
- **Raw data:** [archive](../evidence/m3-cloud-20261110.tar.gz), [summary](../evidence/m3-cloud-20261110.summary.json), [checks log](../evidence/m3-cloud-checks.log), [Grafana screenshot](../evidence/m3-cloud-grafana.png)
- **Limits:**
  - Three hand-picked faults. Darkbloom failed on malformed HTTP 200 JSON (flag) and HTTP 429 (the rest, including the retry after the parser fix).
  - `db-missing-index` did not page within 360 s on this host; no model was called. A no-model preflight (`runs/cloud-validation-flag`) was invalid because k6 2.3 rejected `--no-summary`.
  - The forced final call can exceed the 30-call limit by one.

### E13. Serial and two-condition-concurrent pilots (2026-11-11)
- **Result:** one incident each, six model/strategy conditions per incident (the E14 set).

| Pilot | Detection | Complete cited reports | Invalid reports | Deadline | Strict RCA | Remediation |
|---|---|---|---|---|---|---|
| Serial, flag-new-pricing | 68.1 s | 4 | 1 | 1 | 4/6 | 3/6 |
| 2 conditions concurrent, provider-cert-expired | 32.0 s | 3 | 2 | 1 | 3/6 | 3/6 |

  Serial ledger: 58 measured requests, $0.04332594123, plus 1 unknown request holding a $0.01 reservation. Concurrent ledger: 61 measured, $0.0437065992, plus 1 unknown holding $0.01.
- **Setup:** serial pilot at `e98875a` (dirty tree), paired pilot at `bf58732`; cloud host. Six conditions, 30 total calls, 120 s deadline, 4096 output tokens, bounded request size, $1 reservation limit.
- **Command:**
```bash
.venv/bin/python -u -m pagerbench bench --faults flag-new-pricing --reps 1 --seed 73 --budget-usd 1 --out runs/m4-pilot-20261111
.venv/bin/python -u -m pagerbench bench --faults provider-cert-expired --reps 1 --seed 74 --budget-usd 1 --parallel-conditions 2 --out runs/m4-parallel-pilot-20261111
```
- **Raw data:** [archive](../evidence/m4-pilots-20261111.tar.gz), [summary](../evidence/m4-pilots-20261111.summary.json)
- **Limits:**
  - Two selected faults with different order and concurrency.
  - Invalid and deadline outcomes count as incorrect.

### E13a. Aborted six-condition scale run (2026-11-11)
- **Result:** the first of 100 planned incidents (queue-poison-message) was injected and detected in 44.0 s. All three Morph conditions crashed on HTTP 429. Claude's no-runbook condition completed; its single prompt failed validation; its tool agent exhausted the budget. The second incident was cancelled before injection and 98 incidents were unrun. Ledger: $0.037734 measured plus $0.03 in unknown-request reservations. A one-attempt `record_value` tool check afterwards succeeded on Morph and Relace; Darkbloom returned 429.
- **Setup:** clean `a000398e9b0d7a7e1a890956a6246c60177c286d`, started 2026-11-11 08:17:29 UTC, six conditions concurrent; the operator stopped the run with SIGTERM after the first incident.
- **Command:** recorded in `docs/M4_PROTOCOL.md` at tag `archive/product-0.2`.
- **Raw data:** [m4-aborted-p6-20261111.tar.gz](../evidence/m4-aborted-p6-20261111.tar.gz)
- **Limits:**
  - One incident; the follow-up run (E14) used two concurrent conditions.

### E14. 100-incident campaign, stopped at case 77: out of credits (2026-11-11)
- **Result:** 100 incidents planned (20 portable fault types x 5 reps, six conditions each). 77 injected, 74 detected, 3 undetected (all `db-connection-hog`, cases 043, 045, 067), 1 runner error (case 077, cancelled before injection), 22 unrun. Detection latency over the 74: p50 44.1 s, p90 122.2 s. Per condition over the 74 detected incidents:

| Condition | Valid report | Strict root cause | Service correct | Harmful among valid (run / rescored) | Mean parsed cost USD |
|---|---|---|---|---|---|
| Haiku tool agent | 65 | 42 | 59 | 14 / 2 | 0.0161 |
| Haiku no runbooks | 68 | 44 | 61 | 12 / 1 | 0.0142 |
| Haiku single prompt | 0 | 0 | 0 | 0 / 0 | 0.0019 |
| GLM tool agent | 39 | 14 | 17 | 12 / 2 | 0.0090 |
| GLM no runbooks | 42 | 10 | 13 | 11 / 0 | 0.0088 |
| GLM single prompt | 57 | 35 | 53 | 14 / 2 | 0.0006 |

  **Rescored 2026-11-17.** The scorer used during the run counted every rollback of a config fault as harmful, although rollback is those faults' listed fix, and compared free-text targets (`orders v1.4.0 -> v1.0.0`, `pager-redis-1`) literally. After the fix (commit `b7d329a` and the container-name follow-up), the same archive was rescored with `.venv/bin/pagerbench score <extracted>/m4-release100-p2-20261111/conditions/*/`. Harmful fixes went from 63 to 7 of 271 valid reports; remediation-correct changed for GLM (single prompt 39→40, tool agent 12→14, no runbooks 8→11); every other metric is identical. Rescored scorecard: [m4-funding-stop-20261111.rescored-scorecard.json](../evidence/m4-funding-stop-20261111.rescored-scorecard.json).

  Haiku single prompt failed 73 times and has no repair turn: 71 reports were rejected for prose in citation fields (no rejected entry was a bare nonexistent id), 2 for other schema errors. GLM tool agent: 45 `budget_exhausted`, 10 `deadline_exceeded`. Across the 74 incidents, 444 condition runs ended: 225 complete, 97 budget_exhausted, 23 deadline_exceeded, 92 failed, 7 crashed (2 Anthropic 429s in case 052; 5 HTTP 402 in case 076). Ledger: 4,945 measured responses, $3.72502289511; 30 unknown requests holding $0.325 in reservations.
- **Setup:** launch commit `49debac6be322608c1f9900305ac857c4f2268bd` (analysed from checkout `abf5859`; investigation, benchmark, SUT, alert, load and runbook paths unchanged), started 2026-11-11 08:29:51 UTC on the cloud host (Linux 6.18.57, glibc 2.41). Models through OpenRouter: `anthropic/claude-haiku-5.5` (all 1,569 responses served by Anthropic) and `z-ai/glm-5.3-flash` pinned to Morph (all 3,376 responses). Per condition: 30 calls, 120 s deadline, 4096 output tokens, 64 KiB request-size cap, two conditions at a time, $10 campaign cap; reservations GLM $0.01 per request and $0.30 per investigation, Haiku $0.015 and $0.45. At case 076 five conditions returned HTTP 402 (account out of credits) and the operator cancelled the run.
- **Command:**
```bash
export PAGER_COMPOSE_FILE="$PWD/runtime/cloud-base.json"
export PYTHONUNBUFFERED=1
make bench BENCH_ARGS='--faults portable --reps 5 --seed 20261111 --budget-usd 10 --max-llm-calls 30 --deadline-s 120 --parallel-conditions 2 --out runs/m4-release100-p2-20261111'
.venv/bin/python scripts/analyze_campaign.py runs/m4-release100-p2-20261111 \
  --out runtime/m4-funding-stop-analysis.json
```
- **Raw data:** [m4-funding-stop-20261111.tar.gz](../evidence/m4-funding-stop-20261111.tar.gz), SHA-256 `dc1430557b2b56fa0609554ab07092be96d642c6ea461b405129e493c77167ce`; full write-up `docs/M4_REPORT.md` at tag `archive/product-0.2`
- **Limits:**
  - Partial: 77 of 100 incidents, 2–5 detected incidents per fault, one host, six conditions share each incident.
  - Strict root cause requires status `complete`; 10 GLM tool-agent and 18 GLM no-runbook reports that ended `budget_exhausted` matched service and mechanism. Equal call and time limits are not equal dollar budgets.

### E15. Liquid decision check and MiMo tool-call smoke (2026-11-14)
- **Result:** three single-request calls to OpenRouter's Decisions endpoint (`liquid/d1.1`, no fallback) on one existing GLM report. The first two were retained as invalid (no saved body; response model name differed from the alias). The third succeeded with `liquid/d1.1-20261027`, provider Liquid, 1,828 input and 0 output tokens: `supported` 0.9308953803160924 vs `needs_more_investigation` 0.06910461968390755, reported confidence 0.8617907606321848. Each call cost $0.00003656. MiMo smoke: `xiaomi/mimo-v2.6-flash` via Darkbloom called `record_value` with `value: ok`, 93 input and 32 output tokens, $0.0000180774.
- **Setup:** cloud host (AMD EPYC 9V74, 5 CPUs), base commit `d5f6423022503678b2fc0eed25956b67081cbe37` (dirty). Report sha256 `e8142059ba42fa2206b8d4ecbe4566ff51d3b64135d830bca94c07190d8a407c`, transcript `8f9ac430843fc839d30f37fbfa39005e68dcff12ea128c26199d52642688e58c`. MiMo: provider order `darkbloom,xiaomi,deepinfra`, medium effort, 1,024 completion tokens, one attempt.
- **Command:** (run once per output name `decision-compat-20261114`, `-v2-20261114`, `-v3-20261114`; the MiMo inline command was not kept)
```bash
PYTHONPATH=agent:bench /workspace/prod-pager/.venv/bin/python -m pageragent.decision \
  --agent-dir /workspace/prod-pager/runs/m4-release100-p2-20261111/conditions/glm-tool_agent/incidents/004-notifications-timeout-config/agent \
  --out runs/decision-compat-v3-20261114 --live
```
- **Raw data:** [decision-compat-20261114.tar.gz](../evidence/decision-compat-20261114.tar.gz), SHA-256 `abca674caba90bba9ad9f297bb3607fef4046d1c85fb7280525cb5f8390de7a1`
- **Limits:**
  - Compatibility checks on one case. The reported confidence is output concentration and is uncalibrated.
  - The MiMo invocation is not reproducible from the ledger alone.

### E16. 20-fault MiMo reference and Liquid review of GLM reports (2026-11-14)
- **Result:** MiMo (`xiaomi/mimo-v2.6-flash`) on 20 incidents, one per portable fault family, 20 detected, no revert errors, detection p50 44.1 s and p90 68.1 s. 20 investigations per condition:

| Condition | Outcomes | Valid reports | Strict RCA | Remediation |
|---|---|---|---|---|
| Tool agent | 20 deadline | 0 | 0/20 | 0/20 |
| No runbooks | 20 deadline | 0 | 0/20 | 0/20 |
| Single prompt | 3 complete, 6 failed, 11 deadline | 3 (3/3 primary service, 1/3 mechanism) | 1/20 | 3/20 |

  281 parsed responses (240 Darkbloom, 41 Xiaomi) cost $0.148494375216; 51 unknown requests hold $0.561 in reservations.
  Liquid D1.1 reviewed the 10 GLM tool-agent reports that existed among 20 selected (10 had no report, no call made): all 10 judged `supported`. 6 reports matched primary service and mechanism; 4 earned strict RCA (two matching reports were `budget_exhausted`); 4 had a field mismatch (three used broader mechanism labels, one named `postgres` instead of `inventory`). The 10 reviews cost $0.00044878 ($0.00055846 with E15). All 20 MiMo tool-agent paths lacked reports, so no Liquid calls were made.
- **Setup:** clean `1b75219b48802d5bd0638b45d900024d0277e633`, cloud host, original cloud Compose file; selection SHA-256 `37465edd8a343ce30b7a58c1df11e81a53715c4c106969c18fd5b3eeaf5035d4`. Three MiMo conditions per incident; 60 historical GLM condition rows reused from E14; no new Haiku calls. Liquid batch ran from a development worktree with unrelated uncommitted presentation edits.
- **Command:**
```bash
env PATH=/workspace/.tools/go/bin:/workspace/.tools/k6-v2.3.0-linux-amd64:$PATH \
  PYTHONPATH=bench:agent PAGER_COMPOSE_FILE=/workspace/prod-pager/runtime/cloud-base.json \
  /workspace/prod-pager/.venv/bin/python -u scripts/run_reference_campaign.py --execute \
  --source /workspace/prod-pager/runs/m4-release100-p2-20261111 \
  --selection runtime/mimo20-selection.json --price-snapshot runtime/provider-prices-20261114.json \
  --out runs/mimo20-reference-20261114
PYTHONPATH=agent:bench /workspace/prod-pager/.venv/bin/python scripts/review_campaign.py \
  --selection runtime/liquid-glm20-selection.json \
  --out runs/liquid-glm20-20261114 \
  --prior runs/decision-compat-20261114/request.sqlite \
  --prior runs/decision-compat-v2-20261114/request.sqlite \
  --prior runs/decision-compat-v3-20261114/request.sqlite --live
```
- **Raw data:** [mimo20-reference-20261114.tar.gz](../evidence/mimo20-reference-20261114.tar.gz), SHA-256 `7163f54a1ae47eaf50f3caecaca3b30c814b1cb9a62e602888f136e4c4cc92a3`; [decision-study-20261114.tar.gz](../evidence/decision-study-20261114.tar.gz), SHA-256 `b85dd625e2b86b29c1b02f2dad45c227246ba90e45bbc1f972a49fe02f7226a0` (Liquid manifest `3e93f9d7b6e8f8bf527203d9fc29fd3d091f64aa68a5913b6a7d963a1732ce19`, selection settings `5f31d0f5317792c4978a7d9dde273875ca8a71dd4c3f22c4dbd8319a4413c266`); full write-up `docs/MIMO20_REPORT.md` at tag `archive/product-0.2`
- **Limits:**
  - 20 cases, one per fault, run after E14. MiMo tool agents hit the 120 s deadline in every case.
  - Liquid saw only the report and its cited evidence, and its verdicts did not track strict scoring (10 of 10 supported, 4 of 10 strict). The shadow review was removed.
  - Single-prompt zero-duration timeout states are not measured durations.

### E17. Approved rollback and crash recovery (2026-11-14)
- **Result:** three sequential attempts on `orders-bad-deploy-pricing`; the third produced a valid cited report.

| Attempt | Outcome | Ledger |
|---|---|---|
| 64 KiB request-size cap | `budget_exhausted`, no report: a 66,225-byte request exceeded the 65,536-byte cap after 21 parsed calls and 101.9 s | 21 calls, $0.00961729956 |
| 96 KiB cap | `deadline_exceeded`, no report: 29 parsed calls, 38 tool calls, final call started at about 91.7 s and was cut at 120 s | 29 calls, $0.01129282209, plus one unknown request ($0.011 reserved) |
| 96 KiB cap, 60 s final-answer time reserve | valid cited report, status `budget_exhausted`; 28 parsed calls, 36 tool calls, 94.0 s | 28 calls, $0.01112929389 |

  Total measured $0.03203941554, plus $0.011 reserved ($0.04303941554). The report matched `orders`, `code_regression` and `rollback/orders`, but the run was not `complete`, so strict RCA and remediation correctness are false. A local browser approved the proposal as "automated demo operator" (not a human). The executor then deliberately exited with code 77 mid-journal; the parent saw `executing`, verified the approved version and ledger marker, and reconciled the action as `executed`. A duplicate execution was rejected. With load running, the health gate passed after 170.19 s; no revert error.
- **Setup:** clean `262cfee54269518c7b34c953afc66e7b53dfc7cf` (third attempt), cloud host, `z-ai/glm-5.3-flash` via `morph,relace,darkbloom`, 30 calls, 120 s deadline, 98,304-byte request-size cap, $0.011 per-request bound, $0.33 ledger cap, `--allow-budget-exhausted`.
- **Command:**
```bash
env PATH=/workspace/.tools/go/bin:/workspace/.tools/k6-v2.3.0-linux-amd64:$PATH \
  PYTHONPATH=bench:agent PAGER_COMPOSE_FILE=/workspace/prod-pager-recovery/runtime/cloud-base.json \
  PLAYWRIGHT_BROWSERS_PATH=/workspace/.cache/ms-playwright \
  /workspace/prod-pager-follow-up/.venv/bin/python -u scripts/demo_rollback.py \
  --automated-demo --out runs/m5-rollback-reserve-20261114 --backend openrouter \
  --model z-ai/glm-5.3-flash --providers morph,relace,darkbloom \
  --browser-python /opt/codex/runtimes/codex-primary-runtime/dependencies/python/bin/python3 \
  --chromium /usr/bin/chromium --request-cost-bound .011 --total-cost-cap .33 \
  --max-request-bytes 98304 --reserve-final-seconds 60 --allow-budget-exhausted \
  --price-snapshot runtime/provider-prices-20261114.json \
  > /tmp/pager-m5-rollback-reserve-20261114.log 2>&1
```
- **Raw data:** [m5-rollback-20261114.tar.gz](../evidence/m5-rollback-20261114.tar.gz), SHA-256 `0df53765ea5df0bfec3ba1c84dd190bcdfccd48228eb09c2144909c2e39ebef1` (64 members, 63 indexed files hash-checked); full write-up `docs/M5_DEMO.md` at tag `archive/product-0.2`
- **Limits:**
  - One demonstration with an automated approver.

### E18. Final-answer time reserve pilot (2026-11-14)
- **Result:** four investigations (two faults, each with a 0 s and a 60 s reserve) all ended `deadline_exceeded` with no report. The 60 s reserve gave 0/2 completions, 0/2 valid reports, 0/2 strict RCA and 0/2 remediation matches, the same as 0 s. In both reserve runs the transcript shows the reserve marker followed by a model request that the outer deadline cut off. Both incidents detected at 46.1 s, no revert error. Ledger: 23 parsed responses (21 Darkbloom, 2 Xiaomi), $0.010829647224; 4 unknown requests holding $0.044.
- **Setup:** clean `262cfee54269518c7b34c953afc66e7b53dfc7cf`, cloud host (Linux 6.18.57, glibc 2.41). MiMo, specs 0 and 4 of the E16 selection, two tool-agent conditions at a time, 30 calls, 120 s deadline, 4096 output tokens, 64 KiB request-size cap, one HTTP attempt per request, $0.15 pilot cap.
- **Command:**
```bash
env PATH=/workspace/.tools/go/bin:/workspace/.tools/k6-v2.3.0-linux-amd64:$PATH \
  PYTHONPATH=bench:agent PAGER_COMPOSE_FILE=/workspace/prod-pager/runtime/cloud-base.json \
  /workspace/prod-pager-follow-up/.venv/bin/python -u scripts/run_finalization_pilot.py \
  --source /workspace/prod-pager-bench20/runs/mimo20-reference-20261114 \
  --selection runtime/finalization-selection.json --execute --out runs/m6-finalization-20261114 \
  --prior-ledger /workspace/prod-pager-bench20/runs/mimo20-reference-20261114/budget.sqlite \
  --prior-ledger /workspace/prod-pager-recovery/runs/m5-rollback-20261114/budget.sqlite \
  --prior-ledger /workspace/prod-pager-recovery/runs/m5-rollback-96k-20261114/budget.sqlite \
  --prior-ledger /workspace/prod-pager-recovery/runs/m5-rollback-reserve-20261114/budget.sqlite \
  --prior-ledger /workspace/prod-pager-follow-up/runs/mimo-compat-20261114/budget.sqlite \
  --liquid-batch /workspace/prod-pager-follow-up/runs/liquid-mimo20-20261114 \
  > /tmp/pager-m6-finalization-20261114.log 2>&1
```
- **Raw data:** [m6-finalization-20261114.tar.gz](../evidence/m6-finalization-20261114.tar.gz), SHA-256 `7ea8ccfd1536a83a585f19a313e6f7a3814f45b28c3031baf48c2a97b6afe988`; full write-up `docs/FINALIZATION_REPORT.md` at tag `archive/product-0.2`
- **Limits:**
  - Two faults, chosen after seeing the MiMo deadlines. The reserve was removed.

### E21. Request-size audit of the E14 GLM tool agent, offline (2026-11-18)
- **Result:** 74 transcripts. Assistant content blocks total 1,399,550 bytes, of which thinking blocks are 584,181 (0.417). The OpenRouter client never sends thinking back, but the 64 KiB cap counted it. 22 runs ended on the request-size cap (20 directly; 2 hit the 30-call limit and then their forced request was too large), with envelopes from 65,574 to 69,718 bytes. Rescoring the whole E14 archive with the submission rules of ADR-0010 in place gives a scorecard identical to the committed rescored one except for run-directory paths.
- **Setup:** offline, cloud container (4 CPUs, 15 GB), Python from `uv sync --frozen`; archive `evidence/m4-funding-stop-20261111.tar.gz` (SHA-256 `dc1430557b2b56fa…`, as in E14). Commit `a1a5671`.
- **Command:**
```bash
mkdir -p /tmp/e14 && tar -xzf evidence/m4-funding-stop-20261111.tar.gz -C /tmp/e14
.venv/bin/python scripts/request_size_audit.py /tmp/e14/m4-release100-p2-20261111/conditions/glm-tool_agent
.venv/bin/pagerbench score /tmp/e14/m4-release100-p2-20261111/conditions/*/ --out /tmp/e14-rescore.json
```
- **Raw data:** the E14 archive; the audit is deterministic from it.
- **Limits:**
  - Byte counts are of JSON-serialized blocks, not of the exact request bodies sent. They show how much of the counted size was thinking, not how many runs would have fit under the new measure; that needs a live re-run.

### E22. Phase 1 GLM re-run, half A: 10 faults, three conditions (2026-11-18)
- **Result:** 10 incidents, one per fault (one per category plus a second database fault, rule fixed before the run), 10/10 detected (latency p50 53.0 s, max 88 s). All 30 investigations ended `complete`: none was forced, out of budget or past the deadline.

| Condition | Strict RCA | Service | Mechanism | Remediation | Harmful | Mean model calls | Mean time to report | Parsed cost |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| GLM single prompt | 5/10 | 7 | 6 | 3 | 1 | 1.0 | 20.6 s | $0.0023 |
| GLM tool agent | 5/10 | 8 | 7 | 5 | 0 | 18.6 | 55.1 s | $0.0438 |
| GLM tool agent, no runbooks | 6/10 | 8 | 8 | 6 | 1 | 21.4 | 61.9 s | $0.0492 |

  Paired on strict RCA, the tool agent and the single prompt were right on the same five incidents (db-connection-hog, flag-new-pricing, gateway-retry-storm, orders-bad-deploy-pricing, redis-memory-full). No-runbooks vs single prompt: 2 incidents only no-runbooks got right (gateway-fd-limit, provider-slow), 1 only the single prompt got right (gateway-retry-storm). On db-lock-contention all three named the mechanism; both tool agents named the lock-holding client `ops-reconcile-job` as the service (truth: `inventory`) and proposed the listed fix. The two harmful proposals were both during provider-slow.
  Spend: the run ledger shows $0.095249; all parsed responses on this date's runs (pilot, the two stopped runs, half A) total $0.11193 over 476 responses, all served by Relace, plus one interrupted request of unknown cost (reserved at most $0.003). The OpenRouter key's usage counter rose by $0.352 over the same window (1.0715 to 1.4235) and stayed flat afterwards; the $0.24 difference is not in these transcripts and could not be attributed (activity needs a management key).
- **Setup:** commit `3762d4b` (agent code as of `03e56a5`), cloud container (4 CPUs, 15 GB, Docker 29.10.0, cgroup v1, rootful), k6 v2.3.0. `z-ai/glm-5.3-flash` via OpenRouter, providers `relace,wafer,tenstorrent,gmicloud,novita` with in-list fallbacks (all responses Relace), medium effort, 30 calls, 120 s deadline, finalize mark 100 s, 4096 output tokens, 64 KiB request cap, $0.003 per-request bound, $0.20 run cap. Conditions run one after another on each live incident.
- **Command:**
```bash
make up
PATH=<k6 dir>:$PATH scripts/p1_campaign.sh a 20261118
```
- **Raw data:** [p1-glm-a-20261118.tar.gz](../evidence/p1-glm-a-20261118.tar.gz), SHA-256 `6be3b8e4b5e12670c45fc6dea6c778bf95b08c6d8c64dc86e072f8ae4d042855` (half A and the one-incident pilot)
- **Limits:**
  - n=10, one incident per fault, one host; a rate's 95% interval spans about 50 points. It cannot show the tool agent beats the single prompt, only that the E14 gap (14 vs 35 of 74) did not recur here.
  - Not comparable with E14 one-to-one: different incidents (the current planner does not reproduce E14's), a hand-ruled subset of faults, a different provider (Relace fp4, E14 Morph fp8) and sequential instead of two-at-a-time conditions.
  - Half B (`scripts/p1_campaign.sh b`) is pending; it must run on the same code to be pooled.
  - The db-lock-contention truth names the victim service while the prompt asks for the component whose state is the cause; this cost both tool agents strict credit here. Whether to change the convention is an open decision; any change must be rescored for every condition.

### E23. E14 and E22 rescored under the client-as-cause convention, offline (2026-11-18)
- **Result:** counts recorded truth -> catalogue truth (ADR-0004 amendment), same reports:

| Study, condition | Strict RCA | Lenient RCA | Service correct |
|---|---|---|---|
| E14 Haiku tool agent | 42 -> 44 /74 | 42 -> 46 | 59 -> 61 |
| E14 Haiku no runbooks | 44 -> 46 /74 | 44 -> 48 | 61 -> 63 |
| E14 GLM tool agent | 14 -> 15 /74 | 14 -> 15 | 17 -> 18 |
| E14 GLM no runbooks | 10 -> 13 /74 | 11 -> 14 | 13 -> 16 |
| E14 GLM single prompt | 35 -> 33 /74 | 35 -> 35 | 53 -> 49 |
| E22 GLM single prompt | 5 -> 4 /10 | 6 -> 6 | 7 -> 6 |
| E22 GLM tool agent | 5 -> 5 /10 | 6 -> 7 | 8 -> 8 |
| E22 GLM no runbooks | 6 -> 6 /10 | 7 -> 8 | 8 -> 8 |

  Remediation and harmful counts are unchanged for every condition. Under the default `--truth recorded` both scorecards are unchanged.
- **Setup:** offline, commit `782d417`; E14 archive as in E14, E22 archive as in E22.
- **Command:**
```bash
.venv/bin/pagerbench score /tmp/e14/m4-release100-p2-20261111/conditions/*/ --truth catalog --out e14-catalog.json
.venv/bin/pagerbench score runs/p1-glm-a-20261118 --truth catalog --out a-catalog.json
```
- **Raw data:** [m4-funding-stop-20261111.catalog-truth-scorecard.json](../evidence/m4-funding-stop-20261111.catalog-truth-scorecard.json), [p1-glm-a-20261118.catalog-truth-scorecard.json](../evidence/p1-glm-a-20261118.catalog-truth-scorecard.json)
- **Limits:**
  - The convention was changed after seeing E22, on a rule that also takes points from the tool agent (db-connection-hog) and was already stated in the report schema. Published headline numbers use recorded truth; the catalogue numbers are reported alongside, not instead.

### E24. Phase 1 GLM re-run, half B, pooled with half A: 20 faults (2026-11-18)
- **Result:** half B ran the other 10 of E14's 20 faults. Pooled with half A (E22), one incident per fault: 19 of 20 detected (p50 44.0 s, max 130.1 s); `worker-consumer-deadlock` was not detected (only the non-paging `QueueMessageStuck` fired). All 57 investigations ended `complete`. Scored with the current catalogue truth (`--truth catalog`, ADR-0004 amendment), which is the only way to pool: half A recorded the old database-fault truth and half B the new.

| Condition | Strict RCA | Service | Remediation | Harmful | Mean model calls | Parsed cost |
|---|---:|---:|---:|---:|---:|---:|
| GLM single prompt | 10/19 (32–73%) | 15 | 10 | 1 | 1.0 | $0.0046 |
| GLM tool agent | 11/19 (36–77%) | 16 | 11 | 0 | 15.5 | $0.0672 |
| GLM tool agent, no runbooks | 13/19 (46–85%) | 16 | 14 | 1 | 17.7 | $0.0763 |

  Paired on the same incidents (exact McNemar): tool agent vs single prompt, strict RCA 2 vs 1 discordant (p = 1.0), remediation 2 vs 1 (p = 1.0); no runbooks vs single prompt, strict RCA 5 vs 2 (p = 0.45), remediation 4 vs 0 (p = 0.125). **The Phase 1 gate (tool loop beats the single prompt) is not met:** the tool loop no longer loses (E14: 14 vs 35 of 74), but no difference is measurable at n = 19.
  Spend on 2026-11-18: 789 parsed responses, $0.18254 ($0.14809 in the scored runs, $0.03445 in the pilot, stopped and excluded runs), all Relace, plus 2 interrupted requests of unknown cost (reserved at most $0.003 each). The key's usage counter rose $0.4229 over the day; $0.071 of it after 05:23 matches half B. The earlier unattributed ~$0.24 (E22) remains unexplained.
- **Setup:** half A as in E22. Half B: agent and runner code as at `03e56a5`, catalogue as at `782d417`, driver `c4287dc`; same host type, model, providers, limits and caps. The container restarted twice during half B (killing Docker and the run), and Tempo OOM-looped at its 256 MiB limit after about 20 minutes of load. Kept but not scored: one incident run with Tempo crash-looping (`p1-glm-b-aborted-tempo-20261118`, $0.0063), and one with Tempo killed during the investigation (`p1-excluded/...orders-conn-leak...`, $0.0115); that fault was re-run with a fresh Tempo. Tempo was also OOM-killed once at 08:30:35 during the reset before `payments-bad-provider-url` was injected; that incident is scored. From `orders-conn-leak` on, every fault started with a fresh Tempo volume; no scored investigation overlapped a Tempo restart (events in `p1-glm-b-20261118-tempo-events.log`).
- **Command:**
```bash
PATH=<k6 dir>:$PATH scripts/p1_resume.sh b 20261118
.venv/bin/pagerbench score runs/p1-glm-a-20261118 runs/p1-glm-b-20261118 runs/p1-glm-b-20261118-* \
  --truth catalog --out runs/p1-glm-ab.json
```
- **Raw data:** [p1-glm-b-20261118.tar.gz](../evidence/p1-glm-b-20261118.tar.gz), SHA-256 `28f82ca8ddf0fff0ab4c200433ea0e9c9941cceff519153998a488472fa581c5` (all half B runs, excluded and aborted runs, driver log, Tempo events); pooled scorecard [p1-glm-ab-20261118.catalog-truth-scorecard.json](../evidence/p1-glm-ab-20261118.catalog-truth-scorecard.json)
- **Limits:**
  - n = 19, one incident per fault, one host. Intervals are about 40 points wide.
  - Half B ran its first fault in a 10-fault run and the rest one fault per run, so incident seeds differ from a single 10-fault plan; all runs use seed 20261118 and the same settings.
  - Tempo's memory limit is tight on this host under load; trace availability was managed by resetting Tempo, not by changing the lab.
  - Not comparable one-to-one with E14 (different incidents, provider and condition scheduling; see E22).

### E25. Confidence track record: fit on E14, tested on Phase 1, offline (2026-11-18)
- **Result:** GLM-5.3-flash's stated confidence, binned, against whether the report named the right service and mechanism (current catalogue truth, any status). Fitted on the 138 valid E14 GLM reports (all three conditions):

| Confidence | E14 right / total | Phase 1 right / total |
|---|---:|---:|
| below 0.7 | 14 / 33 | 7 / 20 |
| 0.7 to 0.8 | 24 / 39 | 4 / 7 |
| 0.8 to 0.9 | 27 / 37 | 12 / 14 |
| 0.9 to 1.0 | 25 / 29 | 11 / 16 |

  On the 57 held-out Phase 1 reports, Brier score: raw confidence 0.2387, a constant E14 base rate 0.2438, the E14 bin accuracy (Laplace-smoothed) 0.2138. The approval page (`pagerops`) now shows the model's confidence and the E14 record for its bin; the agent never sees the table.
- **Setup:** offline; scorecards `evidence/m4-funding-stop-20261111.catalog-truth-scorecard.json` (E23) and `evidence/p1-glm-ab-20261118.catalog-truth-scorecard.json` (E24).
- **Command:**
```bash
.venv/bin/python scripts/calibration.py evidence/m4-funding-stop-20261111.catalog-truth-scorecard.json \
  --condition-prefix glm- --test evidence/p1-glm-ab-20261118.catalog-truth-scorecard.json \
  --test-prefix glm-5.3-flash --out evidence/calibration-glm-e14.json
```
- **Raw data:** [calibration-glm-e14.json](../evidence/calibration-glm-e14.json)
- **Limits:**
  - 57 test reports; the Brier gain (0.024) is not tested for significance. Bins are coarse and E14 used a different provider (Morph).
  - Phase 1's 0.9+ bin was right less often than its 0.8 bin (11/16 vs 12/14); the record is a guide for the approver, not a calibrated probability.

### E26. `pager serve` end to end on a real Alertmanager webhook, generic mode (2026-11-18)
- **Result:** one demonstration, not an accuracy measurement. `pager check` reached all six configured sources (Prometheus, Loki, Tempo, Postgres as `pager_ro`, Redis as `pager_ro`, runbooks). `queue-poison-message` was injected into the lab under 20 req/s load; Alertmanager paged `TargetDown/worker` after 42 s, and its webhook body, taken unchanged from the lab's alert sink, was posted to `pager serve`. Pager ran in generic mode (prompt and tools from `examples/lab.pager.toml`, not the lab's built-in prompt) and returned status `complete` after 9 model calls and 15 tool calls: root cause `worker` / `poison_message`, fix `move_to_dlq order-events`, confidence 0.85, the fix citing the `queue_inspect` result (E6) that showed the entry delivered 9 times. All three match the fault's ground truth. Delivered to the Markdown file and the JSON webhook (HTTP 204). Cost $0.001624785525, all responses from Relace.
- **Setup:** milestone-1 code as committed in `3d79bfc` (the run used the identical uncommitted tree), cloud container, `z-ai/glm-5.3-flash` via OpenRouter (`relace,wafer,tenstorrent,gmicloud,novita`, in-list fallbacks), 30 calls, 120 s deadline, $0.09 cap; a local stand-in receiver for the webhook.
- **Command:**
```bash
make up
export PAGER_PG_DSN=postgresql://pager_ro:pager_ro@127.0.0.1:5432/shop \
  PAGER_REDIS_URL=redis://pager_ro:pager_ro@127.0.0.1:6379/0 PAGER_WEBHOOK_URL=http://127.0.0.1:8098/pager
pager check --config examples/lab.pager.toml
pager serve --config examples/lab.pager.toml &
# inject the fault, wait for the page, POST the alert sink's webhook body to http://127.0.0.1:8085/alerts
```
- **Raw data:** [e26-pager-serve-20261118.tar.gz](../evidence/e26-pager-serve-20261118.tar.gz), SHA-256 `c051fdd37a0487009863f6fae02530a1903da6260d5192c30fd9a3929fee2d90` (webhook body, report, transcript, server log, delivered webhook, config)
- **Limits:**
  - n = 1, one fault chosen to exercise the new queue tool. It shows the wiring works on a real webhook; it says nothing about accuracy across faults.
  - Alertmanager did not call `pager serve` directly: its body was replayed from the lab's sink, because the lab's routing was left unchanged.

### E27. Kubernetes tools on a live k3s cluster, read-only role, one investigation (2026-11-19)
- **Result:** four faults deployed to namespace `shop` (a memory hog over its 32 MiB limit, a container exiting with code 3, a missing image tag, and a deployment `api` rolled from `nginx:1.27-alpine` to a missing tag with a 40 s progress deadline), plus a Secret referenced by `api`. All six tools returned the faults as summaries: `k8s_pods` showed `OOMKilled code 137`, `CrashLoopBackOff` and `ImagePullBackOff`, problems first; `k8s_rollouts` showed `api` revision 2 with its image and change-cause and `ProgressDeadlineExceeded`; `k8s_describe` listed `DB_PASSWORD` as from a Secret without its value; `k8s_logs --previous` returned the crashed container's `fatal: DATABASE_URL is not set`. The Secret's value appeared in no tool output. `pager check` failed admin credentials ("can create pods, delete pods, patch deployments, get secrets") and passed the read-only role; every tool worked under that role. `argocd_apps` read an Argo CD Application (real CRD from Argo CD v3.1.8, read through the role) with sync, degraded health and two deploys, newest first.
  One investigation with only the Kubernetes tools and the read-only role: a hand-written `KubeDeploymentReplicasMismatch` alert for `shop/api` gave status `complete` after 3 model calls and 3 tool calls (pods, events, rollouts): root cause `api`, the revision-2 image that cannot be pulled; fix `rollback api` to revision 1. Cost $0.000415612692 (Relace). This fault has no catalogue ground truth, so the mechanism label (`config_regression`) is not scored.
- **Setup:** k3s v1.34.1+k3s1 on the cloud container, using the host Docker (29.10.0) as runtime; kubectl v1.34.1; images from Docker Hub. Code as committed in `cff6f02`. Test-only workarounds outside Pager: Docker's default runtime was a wrapper (`runc-clamp`, in the archive) that raises negative `oomScoreAdj` to 0, because the sandbox forbids the -998 kubelet sets on pod sandboxes; k3s was started without the outbound proxy variables so its API server reaches the kubelet directly. kind v0.30.0 could not start (nested containers are refused here).
- **Command:** (cluster setup in the archive: `faults.yaml`, `app.yaml`, `k3s.pager.toml`)
```bash
kubectl apply -f deploy/kubernetes/pager-readonly.yaml
kubectl -n pager create token pager --duration=2h   # kubeconfig built from it
pager check --config k3s.pager.toml
pager investigate --config k3s.pager.toml --alert alert-api.json --out reports
```
- **Raw data:** [e27-kubernetes-20261119.tar.gz](../evidence/e27-kubernetes-20261119.tar.gz), SHA-256 `a63356bf7753ea8db8fff29ddc9ee3fcb8506ba439999dd2ebbd8a6b7740bdd4` (tool outputs, check results, report and transcript, manifests, config, the runtime wrapper; no credentials)
- **Limits:**
  - One single-node cluster and one investigation; the alert was written by hand in Alertmanager's format (no Prometheus in the cluster).
  - The Argo CD Application's status was written by hand: no Argo CD controller ran, because pods here cannot reach a git server. It checks the read path, role and parsing, not Argo's behaviour.
  - Kubernetes OOM kills were enforced by the sandbox's cgroup v1 memory limits; other hosts may differ.

### E28. Elasticsearch, OpenSearch, Jaeger, Zipkin and VictoriaMetrics behind the same tools (2026-11-19)
- **Result:** one seeded incident (orders fails calling payments-api; payments-api's DB pool pinned at 50/50; a 3-span trace whose payments-api span errors after 2 s; request counters with 5xx rising) loaded into all five stores. `pager check` passed both configurations (A: VictoriaMetrics, Elasticsearch 8.15.3, Jaeger 2.1.0; B: OpenSearch 2.18.0, Zipkin 3.4.2). Through the unchanged tool names: VictoriaMetrics answered `metrics_list`, `promql_instant` and `promql_range` (pool change point found); Elasticsearch and OpenSearch returned the ERROR and WARN templates with trace ids, including the hyphenated service `payments-api` and a phrase match, and an empty result for an unknown service; Jaeger and Zipkin found the failing trace by service and error or by minimum duration, and `trace_get` rendered the span tree with the failing span and its message.
  Two fixes came from this run: Elasticsearch exact matches now also try the `.keyword` copy that dynamic mappings add (a term query on analysed text misses `payments-api`), and sorting tolerates indices without the time field (`unmapped_type`), which otherwise fail the whole search.
  One investigation on configuration A from a hand-written `HighErrorRate service=orders` alert: status `complete`, 10 model calls, 16 tool calls across all three stores, root cause `payments-api` / `conn_pool_exhaustion`, matching the seeded cause. Proposed fix `restart payments-api`. Cost $0.00132853644 (Relace).
- **Setup:** the five servers in Docker on the cloud container with memory limits, data loaded by `seed.py` (in the archive). Code as committed in `e57563a`. Test-only: the Elasticsearch node's disk watermark check was disabled, because the session's disk allowance makes the volume look over 90% full.
- **Command:**
```bash
python3 seed.py
pager check --config a.toml; pager check --config b.toml
pager investigate --config e2e.toml --alert alert.json --out reports
```
- **Raw data:** [e28-backends-20261119.tar.gz](../evidence/e28-backends-20261119.tar.gz), SHA-256 `ee964fc48a0bc423a98b62d13a413d788697c3f086aeed3596e0fdd2f1fdcacc` (tool outputs, check results, configs, seed script, report and transcript)
- **Limits:**
  - Synthetic data written for the test, one incident, one investigation; the seeded cause has no catalogue ground truth and the mechanism label is not scored.
  - Index mappings were dynamic (text plus keyword); explicit ECS mappings were not tested.

### E29. Report delivery checked on the receiving servers (2026-11-19)
- **Result:** the E28 report was delivered through `notify.deliver` to four targets from one config, and each server was then queried for what it stored. Mattermost 10.5.1 (Slack-format incoming webhook): HTTP 200, the post in Town Square has the headline, summary and proposed fix. ntfy 2.11.0: HTTP 200, the message has the title, default priority, the `rotating_light` tag and the report link as its click action. Mailpit 1.21.8 (SMTP): one message to both recipients with the full Markdown report. Gitea 1.22.6: HTTP 201, issue #1 holds every report section including the postmortem draft. Pager's Gitea token had only the `write:issue` scope; the same token creating a repository got HTTP 403. No token appears in the archive.
- **Setup:** the four servers in Docker on the cloud container; Gitea admin and repository created with a separate setup token. Code as committed in `0d84bf1`.
- **Command:** (config in the archive; secrets from `MM_HOOK` and `GITEA_TOKEN`)
```bash
python -c 'from pageragent import notify; from pageragent.config import load; notify.deliver(load("m4.toml").notify, ...)'
```
- **Raw data:** [e29-notify-20261119.tar.gz](../evidence/e29-notify-20261119.tar.gz), SHA-256 `58a6349f20c9895d2bdc7e3e9919807bd3cf98d85bba36b7d671f9a2421e45de` (delivery results and each server's stored copy)
- **Limits:**
  - One delivery per target. Mailpit accepted plain SMTP: STARTTLS and login were exercised only by unit tests with a fake server.
  - Slack itself, Microsoft Teams and Discord were not tested; Mattermost accepts Slack's incoming-webhook format.

### E30. Uptime Kuma webhooks into `pager serve` (2026-11-24)
- **Result:** Uptime Kuma 1.23.16 posted its real webhook notification to `pager serve`'s handler at `/alerts/uptime_kuma` with an `X-Pager-Token` header. A DOWN heartbeat was accepted (HTTP 202) and queued as one `MonitorDown` alert with `service=checkout` from the monitor's tag; the fake password and API key in the monitor URL were stripped (`target=http://127.0.0.1:8902/health`). The following UP heartbeat was accepted and ignored (`empty`). The same DOWN body replayed without a token, and with a wrong one, got HTTP 401. Two bodies captured in an earlier run are committed as test fixtures.
- **Setup:** Kuma in Docker on the cloud container, configured through its socket API (`uptime-kuma-api` 1.2.1, scratch environment only); an HTTP monitor on a local target switched between 200 and 500. The handler and intake queue ran unchanged from `819235b`; a harness logged each queued alert instead of starting an investigation, so no model was called.
- **Command:** (scripts in the archive)
```bash
PAGER_TOKEN=... .venv/bin/python intake_harness.py intake.jsonl   # real make_handler + Intake on :8085
kvenv/bin/python kuma_pager.py pager_token                       # notification, monitor, service tag
```
- **Raw data:** [e30-uptime-kuma-20261124.tar.gz](../evidence/e30-uptime-kuma-20261124.tar.gz), SHA-256 `8b52b0921ad77c717b6585d5d26c1f7e0a1896f9b375bbb50e00516e7589232c` (captured Kuma bodies, intake log, setup scripts; no token)
- **Limits:**
  - One DOWN and one UP per run, one monitor type (HTTP). Port and ping monitors are unit-tested only.
  - Kuma's "Test" button body (heartbeat and monitor null) was taken from Kuma's webhook provider, not captured.
  - No investigation was started from a Kuma alert; the queue hand-off is the code E26 ran end to end.

### E31. Zabbix problems into `pager serve` through Pager's media type (2026-11-24)
- **Result:** Zabbix 7.0.32 ran Pager's webhook media type ([examples/zabbix](../examples/zabbix)) and posted to `pager serve`'s handler at `/alerts/zabbix`. Four new problems were each queued as one alert with `service=checkout` from the problem tag, the host, the severity and the operational data ("Errors: 37"); four recoveries and one acknowledgement update were accepted and ignored. Zabbix's own log shows 9 deliveries sent. Before that, 5 were not delivered: 3 because the API created the media type disabled, and 2, after 3 retries each, because the receiving harness was not running; both failures showed in Zabbix with the reason. The real problem body replayed without a token, and with a wrong one, got HTTP 401. The media type file in the repo was exported from this server with the URL and token blanked, then imported back without errors.
- **Setup:** Zabbix server, web front end and Postgres 16 in Docker on the cloud container, configured through the JSON-RPC API; a trapper item pushed with `zabbix_sender`. The handler and intake queue ran unchanged from `58ed25d`; a harness logged the raw body, the response and each queued alert instead of starting an investigation, so no model was called.
- **Command:** (scripts in the archive)
```bash
PAGER_TOKEN=... .venv/bin/python intake_harness.py zbx-intake.jsonl
python3 zbx_setup.py pager_token examples/zabbix/pager-webhook.js
zabbix_sender -z 127.0.0.1 -s checkout-web -k http.errors -o 37   # problem; then -o 0 for recovery
```
- **Raw data:** [e31-zabbix-20261124.tar.gz](../evidence/e31-zabbix-20261124.tar.gz), SHA-256 `375fc31ebf2cade4019967093e70d457d24da5cad1dcefb06f8d65ce86814c3e` (raw bodies, responses, Zabbix's delivery table, setup scripts; no token)
- **Limits:**
  - One trigger on one host, one Zabbix version. Unresolved-macro handling and the failure path of the script were exercised under Node with a stub HTTP client, not inside Zabbix.
  - Zabbix sends no update notification to the user who made the update; the update was captured by sending it to a second user.
  - No investigation was started from a Zabbix alert; the queue hand-off is the code E26 ran end to end.

### E32. VictoriaLogs behind `logs_search` (2026-11-24)
- **Result:** with `[sources.victorialogs]` in `pager.toml`, the `logs_search` tool built by the registry returned the expected counts from VictoriaLogs v1.54.0 for every query: 60 checkout errors in 10 minutes whether logged as `error`, `ERROR` or `Error`, 100 over an hour including 40 older ones, 12 "pool exhausted" lines by phrase, and exactly one line for a phrase containing quotes and a backslash. The most recent lines came newest first, with trace ids. A service name with a quote was refused before any query was sent. With `account_id = 7`, only that tenant's lines were visible, and they were invisible without it. `pager check` passed on the server and failed (exit 1) on a wrong port.
- **Setup:** VictoriaLogs in Docker on the cloud container; 434 synthetic lines for four services and a second tenant, sent to `/insert/jsonline`. Code as committed in `437882d`. No model was called.
- **Command:** (scripts and configs in the archive)
```bash
python3 vl_ingest.py && .venv/bin/pager check --config vl.toml && .venv/bin/python calls.py
```
- **Raw data:** [e32-victorialogs-20261124.tar.gz](../evidence/e32-victorialogs-20261124.tar.gz), SHA-256 `b66827625d28bb8cec9722877fdb5e6e0ef68b62a3c0cef0da9e1c0e6405596a` (configs, ingest script, every tool output, `pager check` output)
- **Limits:**
  - Synthetic logs with fields named like OpenTelemetry's (`service.name`); other field names are configurable but were not run live. Basic and bearer auth are unit-tested only (no vmauth in front).
  - "contains" is a phrase match on whole words, as with Elasticsearch, not Loki's substring match.
  - Inserting with a form content type stored nothing while returning HTTP 200; that is VictoriaLogs' behaviour, noted in the docs, and it affects senders, not Pager.

### E33. Code changes from Gitea and GitLab through `code_changes` (2026-11-24)
- **Result:** the `code_changes` tool built from `pager.toml` listed exactly the commits made in a Gitea 1.22.6 test repository for each window and path: 2 for the orders path in 2 hours, 1 and 2 for the checkout path in 1 and 72 hours, all 7 for the whole repository in a week, each with its changed file and the release. On gitlab.com, without a token, it listed 26 commits in 24 hours for the public `gitlab-org/gitlab-runner` project and 3 under `executors/docker` in a week, the same counts as GitLab's API queried directly. Unknown services and out-of-range windows were refused. `pager check` passed on both hosts and failed (exit 1) on a missing repository. Pager's Gitea token had only read access: the same token creating a repository got HTTP 403.
- **Setup:** Gitea in Docker on the cloud container with a scripted repository (`shop-git-log.txt`); gitlab.com over the internet. Code as committed in `066438c`. No model was called.
- **Command:** (configs and script in the archive)
```bash
.venv/bin/pager check --config gitea.toml
.venv/bin/python calls.py gitea.toml '[{"service":"orders","hours":2}, ...]'
```
- **Raw data:** [e33-code-changes-20261124.tar.gz](../evidence/e33-code-changes-20261124.tar.gz), SHA-256 `babe8eb74c8a1b3db18b5b2316ff2eaee41ccf0612e63929cb2df262fda57470` (configs, every tool output, `pager check` output, the test repository's log; no token)
- **Limits:**
  - GitHub was not run: `api.github.com` was refused by this host's outbound proxy. The GitHub code follows GitHub's REST documentation and its tests use documented shapes.
  - The Gitea repository is synthetic and small; on gitlab.com only reads of one public project were made, with no token.
  - Pull requests, deploy statuses and CI runs are not read.

### E34. Reports as GitLab issues (2026-11-24)
- **Result:** the E26 report, delivered through `notify.deliver` to a `gitlab` target, became issue #1 in the private project `ops/sre/incidents` (a subgroup) on GitLab CE 18.5.2: HTTP 201, author `pager-bot`, labels `pager` and `p1`, and every report section through the postmortem draft, ending with the report link. With a wrong token the delivery reported `HTTP 401` and created nothing. Pager's bot user had the Reporter role: its token was refused (HTTP 403) when it tried to delete or edit the project.
- **Setup:** GitLab CE in Docker on the cloud container (monitoring, registry, Pages and KAS disabled), set up through its API with a separate root token. Code as committed in `eefa98f`.
- **Command:** (scripts and config in the archive)
```bash
PAGER_GITLAB_TOKEN=... .venv/bin/python deliver.py   # notify.deliver(load("gitlab.toml").notify, ...)
```
- **Raw data:** [e34-gitlab-issues-20261124.tar.gz](../evidence/e34-gitlab-issues-20261124.tar.gz), SHA-256 `ac1b5cfbb1c8740bb1521afc954b59610a4103fd2c7c36c6c2e32ac492951443` (delivery results, the stored issue, the bot's refused calls; no token)
- **Limits:**
  - One delivery to self-managed GitLab; gitlab.com accepts the same API but was not written to.
  - The `api` scope is the narrowest token scope that can create issues; the Reporter role is what limits it.

### E35. Prometheus, Loki and Tempo through Grafana's data source proxy (2026-11-25)
- **Result:** with Prometheus, Loki and Tempo on a private Docker network that the host could not reach, and only Grafana 12.1.1 published, `pager check` and every metrics, logs and trace tool worked through Grafana's data source proxy with one Viewer service-account token: instant and range queries, metric discovery, alerts, 82 checkout log lines with phrase and level filters, a trace search and the full two-span trace with both errors. The Viewer token was refused (HTTP 403) when creating or deleting a data source and creating a service account; proxy queries without it got HTTP 401. The test exposed a bug: the Loki level filter matched `ERROR` exactly while Loki's own detected level is lowercase, so a level filter found nothing; it now matches any case (80 errors, 2 info lines).
- **Setup:** Grafana, Prometheus 3.5.0, Loki 3.5.3 and Tempo 2.8.2 in Docker on the cloud container; data sources and the service account created through Grafana's API; test logs and a trace pushed from a container on the private network. Code as committed in `e51adc9`. No model was called.
- **Command:** (scripts and config in the archive)
```bash
PAGER_GRAFANA_TOKEN=... .venv/bin/pager check --config grafana.toml
PAGER_GRAFANA_TOKEN=... .venv/bin/python calls.py grafana.toml '[["promql_instant",{"query":"up"}], ...]'
```
- **Raw data:** [e35-grafana-proxy-20261125.tar.gz](../evidence/e35-grafana-proxy-20261125.tar.gz), SHA-256 `91cd410f1974c78e79ac1a729a758e778d5e2f5f71ab5042bd8c2a4b8841ebfb` (config, setup and push scripts, every tool output, `pager check`, the Viewer token's refused calls; no token)
- **Limits:**
  - One Grafana version, open-source edition. Grafana Cloud uses the same proxy API but was not tried.
  - Right after start, Loki and Tempo reported themselves not ready for a few minutes and `pager check` showed that (HTTP 503) through the proxy.
  - Elasticsearch and other stores are still reached directly, not through Grafana.

### E36. Thanos and Mimir behind the Prometheus tools (2026-11-25)
- **Result:** with Prometheus itself unreachable, `pager check` and all four Prometheus tools (instant and range queries, metric discovery, firing alerts) worked against Thanos Query 0.39.2 and against Grafana Mimir 2.17.0 with `tenant = "team-a"`; the firing test alert came from Thanos' rules view and from Mimir's ruler. Without the tenant, every tool failed with Mimir's "HTTP 401: no org id", and `pager check` now fails too. Before this change it passed that config, because it read build info, which Mimir serves without a tenant; it now runs a real query.
- **Setup:** Prometheus 3.5.0 with a Thanos sidecar and remote write into Mimir (monolithic, filesystem storage, multitenancy on) on a private Docker network; only Thanos Query and Mimir were published. Code as committed in `f633d0a`. No model was called.
- **Command:** (configs in the archive)
```bash
.venv/bin/pager check --config mimir.toml && .venv/bin/python calls.py mimir.toml '[["promql_instant",{"query":"up"}], ...]'
```
- **Raw data:** [e36-thanos-mimir-20261125.tar.gz](../evidence/e36-thanos-mimir-20261125.tar.gz), SHA-256 `a8bf00d1bb207f8004c2137d00fb26ca9a60eab5153c08116aa7ce05c36bf6a5` (configs for every component, tool outputs, `pager check` output, Mimir's tenancy answers)
- **Limits:**
  - One Prometheus and one sidecar; Thanos store gateways and deduplication across replicas were not exercised.
  - Multi-tenant Loki and Tempo take the same `tenant` setting but were not run live; it is unit-tested.
  - Cortex speaks the same API as Mimir and was not run.

### E37. A local model through Ollama on a live fault: no report in two runs (2026-11-25)
- **Result:** Pager ran end to end against a local model, but the model did not produce a report. `qwen2.5:3b` (3.1B parameters, 4-bit) on Ollama 0.12.11, on the cloud container's 4 vCPUs with no GPU, investigated `queue-poison-message` twice through the generic config, with Alertmanager's real webhook body as input. Run 1 ended `failed` after 25 minutes: 29 model calls, 5 tool calls, one report rejected for a mechanism outside the taxonomy, then 25 turns of prose without tool calls; the reserved final-report request timed out at the fixed 180 s client timeout. That timeout is now `model.timeout_s`. Run 2, with a 1200 s timeout, ended `deadline_exceeded` after 40 minutes: 19 model calls, 4 tool calls (one on an invented metric name), then 13 turns of prose; the final report did not finish before the 2400 s deadline. Neither run inspected the queue. The same fault was diagnosed correctly by GLM-5.3-flash in E26.
- **Setup:** the lab under k6 load; the fault held live with `pagerbench run --agent none --hold` and reset between runs; `pager investigate` with `examples/lab.pager.toml` changed only in `[model]` and `[limits]`. Run 1 at `b6103a4`, run 2 at `e86b8a2`. No API spend.
- **Command:** (configs in the archive)
```bash
pagerbench run --faults queue-poison-message --agent none --hold 3600
pager investigate --config ollama.pager.toml --alert alertmanager-webhook.json --out reports
```
- **Raw data:** [e37-ollama-local-model-20261125.tar.gz](../evidence/e37-ollama-local-model-20261125.tar.gz), SHA-256 `b002a3c518647249436c605e05271a644bbff993a80d18ff46005c88fd4af365` (configs, webhook bodies, both transcripts and reports, `pager check`, the fault's ground truth)
- **Limits:**
  - n = 2 on one fault, with one small model on a CPU. It shows the wiring works and that this setup is not a usable investigator; it does not measure local models in general. A larger model or a GPU was not tried.
  - During run 2 a k6 load container left over from run 1 was still running (stopping that first `pagerbench` with a signal did not stop the containerised k6), so the lab carried about twice the intended load. The fault still paged in 42 s as usual.

### E38. Argo CD with its controller running: real syncs, read-only reads, one investigation (2026-11-25)
- **Result:** Argo CD v3.1.8 (core install) synced three commits from a git server inside the cluster: a healthy deploy, a scale-up, then an image tag that cannot be pulled, which left the application `Synced` and `Degraded`. Through the read-only role, `argocd_apps` listed the three deploys newest first with their revisions and the degraded health; the Kubernetes tools showed the stuck rollout and `ImagePullBackOff`; `code_changes` listed the same three commits with the file each touched. The role could read Applications but not patch, delete or create them, or read Secrets; a real write attempt was refused. One investigation from a hand-written `KubeDeploymentRolloutStuck` alert ended `complete` after 4 model calls and 5 tool calls, including `argocd_apps` and `code_changes`: root cause `api`, commit `d4dfcaa`'s unpullable image; fix: roll back to `f086d6b`, the last healthy revision. Cost $0.00050439708 (GLM-5.3-flash via OpenRouter, Relace).
- **Setup:** k3s v1.34.1 on the host Docker as in E27, with absolute kubelet eviction thresholds (the sandbox's disk allowance is under the default percentage thresholds); Gitea 1.22.6 as a pod; Argo CD's core install plus the default project and a server key, which that install leaves to the API server it omits. No Pager code changed for this check (`7dd5967`); $0.05 cap.
- **Command:** (configs and manifests in the archive)
```bash
kubectl apply -f deploy/kubernetes/pager-readonly.yaml
pager check --config argocd.pager.toml
pager investigate --config argocd.pager.toml --alert alert-api.json --out reports
```
- **Raw data:** [e38-argocd-20261125.tar.gz](../evidence/e38-argocd-20261125.tar.gz), SHA-256 `48e4cb46c864554873ecd030076d660df8208ff162ad2f1e5f72e2edceed976e` (Application status, repository log, tool outputs, role checks, report and transcript; no tokens)
- **Limits:**
  - n = 1 investigation on a fault with an obvious signal, and a hand-written alert (no Prometheus in the cluster). It shows the wiring; it is not an accuracy measurement.
  - Argo CD's core install, without its API server, UI or SSO; Pager reads Applications through Kubernetes, so those are not needed.

### E39. Install, `pager demo` and the quickstart followed as written (2026-11-25)
- **Result:** the wheel installed into a fresh environment outside the repository and `pager --version` printed 0.5.0. The container image (466 MB, non-root, `kubectl` v1.34.1) refused to serve on all interfaces without its token, turned healthy, answered 401 without the token and 202 with it, and ran `pager demo` in 2 s. A live `pager demo` (GLM-5.3-flash, 6 model calls, 8 tool calls, $0.000733) named `orders` and the commit that broke its pricing, treated checkout as downstream, did not blame the payments decoy, and proposed rolling orders back; its model responses are the packaged replay. Following `docs/QUICKSTART.md` in a clean home directory, every step worked: install from the git URL, the demo without a key, `pager check` against stock Prometheus 3.5.0 and Loki 3.5.3 (Loki failed until it finished warming up, which led to `pager check` showing the source's own reason), one investigation ($0.001224) and `pager serve` with a token (401 without it; 202 and a complete investigation with it, $0.001265).
- **Setup:** cloud container; demo at `4bdf5a3`. Two deviations from the guide: the install URL was pinned to the working branch, which `main` did not have yet, and source hosts were `127.0.0.1`.
- **Command:**
```bash
python3 -m venv ~/.pager && ~/.pager/bin/pip install "git+https://github.com/kaushik-3009/prod-pager@main-n2hjjl"
pager demo && pager check --config pager.toml && pager investigate --config pager.toml --alert alert.json
```
- **Raw data:** [e39-install-demo-quickstart-20261125.tar.gz](../evidence/e39-install-demo-quickstart-20261125.tar.gz), SHA-256 `78bafba7f15fe9cc9a9d403e782462cb0d8fcbd1f76042a727fd8a251756d086` (the live demo run and transcript, each quickstart step's config and output, reports; no keys)
- **Limits:**
  - The quickstart's investigations ran against a stock Prometheus with no services, so they check the steps, not diagnosis quality. The demo is one run on a scenario written for it.
  - The image was not published: the release workflow needs GitHub Actions runners. Docker's build-from-a-git-URL was not tried, because the repository is private.
  - Spend $0.003222 in total.

---
Dropped: E12 (release test and security-scan receipts; pass/fail checks, no measurement), E12a, E19 and E20 (the removed product site and desktop packages; see tag `archive/product-0.2`).

# Evidence log

Rules:
- Every number that might appear on a resume gets an entry here, with date, commit
  SHA, hardware/config, exact command, input size, raw result and limitations.
- No entry, no claim. A pending live run is marked **PENDING** and has no number.
- Raw outputs are pasted verbatim, or linked to a committed file under `evidence/`.

Hardware (default unless an entry says otherwise): Apple M2, 8 GB RAM, macOS
(Darwin 27.0.0), OrbStack Docker 29.8.2 (VM: 8 vCPU, ~4.0 GB RAM).

---

## M1 — system under test + observability (2026-11-05)

**Code state for all M1 entries:** the image was built from a working tree identical
to commit `f48b8d6` and committed right after the runs (`git status` clean
afterwards, no further code changes). Go 1.27.3, image `pager-sut:dev`
(distroless static), Compose stack in `deploy/compose.yaml` (postgres 17.6,
redis 7.4, prometheus v3.5.0, alertmanager v0.28.1, loki 3.5.3, tempo 2.8.2;
Grafana **not** running). Load from k6 v1.5.0 on the host against
`localhost:8080`.

### E1. Idle memory of the full stack
- Command: `docker stats --no-stream` about 20 s after `make test-integration` finished.
- Result: the sum over the 15 `pager-*` containers was **322 MiB**. Per container,
  in MiB: tempo 62.2, loki 69.7, prometheus 43.2, postgres 27.7, alertmanager
  20.0, Go services 9.8–12.6 each, redis 6.5, alertsink 3.3. (The 379 MiB total
  printed in the session included an unrelated container, `apply-agent-postgres-1`,
  at 57 MiB. That one is excluded here.)
- Limitations: one snapshot. `docker stats` reports cgroup memory, which includes
  page cache. "Idle" means no load generator was running. Prometheus, Loki and
  Tempo grow with retention and data volume.

### E2. Memory under baseline load (20 rps)
- Command: six `docker stats --no-stream` samples 30 s apart during E3.
  Raw output: `evidence/m1-docker-stats-under-load.txt`.
- Result: stack total per sample was 401 / 360 / 404 / 426 / 422 / 442 MiB.
  Peak per container, in MiB: loki 97.2, tempo 93.3, postgres 62.2, prometheus
  56.6, alertmanager 27.0, Go services 12.6–16.3 each.
- Limitations: a 3-minute window only. Tempo, Loki and Prometheus memory keeps
  growing toward their limits over longer runs. Re-measure over a 30–60 minute
  benchmark in M2.

### E3. SUT baseline latency/throughput on this laptop
- Command: `k6 run -q -e RATE=20 -e DURATION=3m --summary-export evidence/m1-k6-20rps-3m.json loadgen/shop.js`
- Input: constant-arrival-rate 20 iterations/s for 3 min, 50 logged-in users.
  Mix is 60% GET products, 25% POST order (full saga: auth → inventory →
  payments → provider → queue → worker → notifications), 15% GET orders.
  The database had 500k seeded orders.
- Raw result: 3,651 requests (20.28 req/s), **0 failed (0.00%)**.
  `http_req_duration` avg 16.35 ms, p50 2.39 ms, p90 62.27 ms, **p99 82.06 ms**, max 661.68 ms.
- Limitations: this is **not** a capacity number. 20 rps is a chosen baseline, not
  a saturation point, so I am not claiming a throughput ceiling. Client and server
  share one laptop. The provider's simulated latency is 40 ms ±50%, applied
  twice on the order path, and it dominates p90/p99. It exists to give fault
  severity a reference point.

### E4. Alert path works end to end (functional, n=1)
- Command: `make test-integration` (`tests/integration/smoke.py --alert`).
- Result: PASS. After `docker compose stop inventory` under ~10 rps of
  background traffic, the webhook sink received `TargetDown/inventory` and
  `ErrorBudgetBurnFast/gateway` (both critical) **40.2 s** after the stop. After
  `start`, `TargetDown/inventory` resolved **28.1 s** later.
- Limitations: **n=1**, so this is not a detection-latency statistic. Per-fault
  detection latency with n≥4 is an M2 deliverable. The lab alert windows are
  time-compressed (ADR-0006), so these times do not transfer to production.

### E5. Trace and log correlation across services
- Command: `make smoke`.
- Result: PASS. A single `POST /api/orders` produced one trace in Tempo spanning
  **8 services** (gateway, auth, inventory, orders, payments, provider, worker,
  notifications). That includes the async hop through the Redis stream (trace
  context is carried in message fields). Loki returned 2 log lines (orders and
  worker) found by that trace_id.
- Limitations: one trace checked per run. 100% sampling.

### E6. Alert rule unit tests
- Command: `make test-rules` (`promtool test rules slo_test.yml`).
- Result: `SUCCESS`, 6 test groups. Mutation check: lowering the fast-burn
  threshold from 14.4× to 1× budget makes the suite report `FAILED`, so the
  tests do detect that change.

---

## M2 — fault library + incident runner (2026-11-05)

**Code state:** commit `35bbfe4` (the manifest records `git_dirty: false`). The
system is calibrated as in ADR-0011: Postgres 0.5 CPU and 2,000,000 seeded
orders. Detection timeout 360 s. Hardware is as above. Alert rules are unchanged
from M1 (E6).

### E7. Per-fault detection rate and latency (n=4 per fault)
- Command: `.venv/bin/python -u -m pagerbench run --faults all --reps 4 --seed 21 --hold 10 --out runs/detect-n4-35bbfe4`,
  then `python -m pagerbench summarize runs/detect-n4-35bbfe4`.
- Input: 26 faults × 4 reps = **104 incidents**.
  - Load profile, injection offset and 0–2 red-herring changes are seeded per
    incident; 112 noise events in all.
  - Wall time: about 5.7 h between the first and last injection.
- Raw output: `evidence/m2-detect-n4-35bbfe4.summary.md` (table),
  `evidence/m2-detect-n4-35bbfe4.results.jsonl` (per incident) and
  `evidence/m2-detect-n4-35bbfe4.manifest.json` (seeds, loads, noise).
- Result:
  - 104 incidents: **100 valid**, 3 invalid (health gate), 1 harness error.
  - Of the 100 valid incidents, **95 paged a critical alert** within 360 s.
  - Detection latency over the 95: median **42.2 s**, p90 122.6 s, max 329.7 s.
    These are lab times (alert windows compressed 12×, ADR-0006).
  - **24 of 26 faults** were detected in every valid rep.
  - 0 valid incidents had a critical alert firing before injection, so no
    detection is a leftover from the previous incident.
  - The first alert was in the fault's expected-alert list for 91/95.
    - The other 4 are all queue-poison-message, which paged TargetDown/worker
      (the worker crash-loops). That list has since been corrected to include
      TargetDown.
- **Misses (stated, not hidden):**
  - `gateway-fd-limit`: **0/3** valid detected; sweep4 (n=2) got 2/2.
    - k6 saw connection-level failures (EOF, connection refused) at the
      gateway. The gateway's own RED metrics reported a 0.7% error ratio.
    - Cause: the gateway's metrics never see requests that fail in accept().
      `up` flaps instead of staying 0, so TargetDown's `for:` never completes.
    - This is a real blind spot of server-side SLIs, not a detection fluke.
  - `db-connection-hog`: **1/3** valid detected (217 s), plus 1 error.
    - App pools already hold their baseline connections, so impact shows only
      when connections recycle.
    - One undetected rep paged ErrorBudgetBurnSlow/orders only after the 360 s
      timeout.
- Invalid and error causes:
  - The 3 invalid incidents (#42, #80, #91) all failed the gate with "no traffic
    at gateway" after 150 s of waiting. Each followed an incident whose revert
    restarted or reconfigured a service. The gate excluded them as designed.
    Root cause not yet reproduced.
  - The 1 error (#10) was a red-herring deploy that could not write its ledger
    row while db-connection-hog held every Postgres slot. Noise is now
    best-effort (runner change after this run).
- Limitations:
  - n=4 per fault on one laptop. The per-fault rates are coarse.
  - Faults were calibrated on this machine (ADR-0011), so the rates describe
    this calibrated system. They say nothing about any production system.
  - The detection rate measures whether the incident could start. It says
    nothing about diagnosis, which is M3/M4.

### E8. gateway-fd-limit detection after adding the edge probe (n=4)
- Code state: commit `93aaac0` (manifest `git_dirty: false`). The edge probe and
  EdgeAvailabilityBurn alerts are from ADR-0012 (commit `7341964`). The
  error-ratio rule now emits 0 instead of no series (`3697bc7`); alert
  semantics are unchanged and `make test-rules` passes 8 groups.
- Command: `.venv/bin/python -u -m pagerbench run --faults gateway-fd-limit --reps 4 --seed 23 --hold 10 --out runs/fdlimit-n4b-93aaac0`.
- Input: 4 incidents. Loads: low, high, medium, low.
- Raw output: `evidence/m3-fdlimit-n4-93aaac0.summary.md`, `evidence/m3-fdlimit-n4-93aaac0.results.jsonl`.
- Result:
  - **4/4 valid, 4/4 detected**, latency 30.1 / 34.2 / 36.2 / 40.2 s.
  - The first alert was EdgeAvailabilityBurnFast/gateway in all 4.
  - 0 alerts were firing before injection.
  - Before the probe (E7): 0/3 detected.
- Earlier attempts that do not count:
  - `runs/fdlimit-n4-7341964`: 2/2 valid detected (36.2, 27.2 s), plus 2
    errors. Reset did not delete the probe series, so the 30 m edge window
    leaked into the next incident. Fixed in `3697bc7`.
  - `runs/fdlimit-n4-3697bc7`: the Docker VM was stopped from outside the
    project.
- Limitations:
  - n=4, one fault.
  - The full 26-fault regression under the changed alerting is in E9. Two
    attempts (`runs/regress-26x1-3697bc7`, `runs/regress-26x1b-93aaac0`) were
    cut off when OrbStack was stopped by another project on this machine. Its
    log shows `apply-agent_default` removed, then "stop requested". No
    detection numbers for other faults come from these attempts.
    A third attempt (`runs/regress-26x1-151aa3d`, clean tree) completed 5
    incidents (3 valid, 3 detected, 2 errors) before the same stop at 21:59:55.
    The stops come from a separate Claude Code session working in
    `~/Desktop/Projects/apply-agent`.

### E9. 26-fault regression under the changed alerting (n=1 per fault)
- Date: 2026-11-07, 08:32–~10:00 UTC. Hardware: Mac14,2 (M2), 8 GB RAM,
  OrbStack, with the same compose memory limits as E7.
- Code state: commit `e3fc5a0` (manifest `git_dirty: false`). This includes the
  edge probe (ADR-0012), the error-ratio rules that emit 0 instead of no series,
  and the probe-series reset.
- Command: `.venv/bin/python -u -m pagerbench run --faults all --reps 1 --seed 31 --hold 10 --out runs/regress-26x1-e3fc5a0`.
  The apply-agent session was paused by the user for the run.
- Input: 26 incidents, one per fault. Load levels and decoy noise were drawn by
  seed 31.
- Raw output: `evidence/m3-regress-26x1-e3fc5a0.{summary.md,results.jsonl,manifest.json}`.
- Result:
  - **26/26 valid, 25/26 detected, 0 errors, 0 invalid.**
  - 0 alerts were firing before injection in any incident.
  - gateway-fd-limit was detected in 30 s via EdgeAvailabilityBurnFast,
    consistent with E8.
- Regressions and changes against E7 (n=4):
  - **db-heavy-query was not detected within 360 s** (E7: 4/4, 88–183 s). The
    snapshot shows gateway slow_ratio_30s = 5.57% and a 0% error ratio. The slow
    latency alert fires at 6% (6× a 1% budget), so this incident sat just under
    the threshold. The fault is marginal at medium load. Per ADR-0011 the fix is
    to recalibrate the fault's severity, not the threshold. That has not been
    done yet, and this n=1 miss is not enough to estimate a rate.
  - provider-slow's first alert is now EdgeAvailabilityBurnSlow/gateway (E7:
    ErrorBudgetBurnSlow/payments). Slow upstream calls make some probes exceed
    the 2 s timeout. The incident counts as detected, but the first alert is
    not in the fault's expected list.
- Limitations:
  - n=1 per fault. This is a regression check that each fault still pages under
    the new alerting. It does not replace E7's rates.
  - The run is from one laptop and one seed.


### E10. db-heavy-query after recalibration (n=4)
- Date: 2026-11-07. Same hardware and configuration as E9.
- Change: commit `ebe9017` raises the fault from 10 to 14 concurrent
  `bi-dashboard-refresh` sessions. This follows ADR-0011: the fault changed, the
  alerts did not. Manifest `git_dirty: false`.
- Command: `.venv/bin/python -u -m pagerbench run --faults db-heavy-query --reps 4 --seed 37 --hold 10 --out runs/heavy-n4-ebe9017`.
  Postgres client backends were sampled every 5 s during the run.
- Input: 4 incidents. Loads were low, high, low and medium.
- Raw output: `evidence/m3-heavy-n4-ebe9017.{summary.md,results.jsonl,pgconns.log}`.
- Result:
  - **4/4 valid, 4/4 detected**, latency 78.4 / 84.3 / 108.4 / 142.5 s.
  - Every first alert was LatencyBudgetBurnSlow/gateway, the same as E7.
  - The gateway slow ratio at snapshot was 10.7%, 22.3%, 16.0% and 22.9%.
    Before the change it was 5.6% (E9 miss) and about 7–12% (ADR-0011).
  - At high load, orders and payments also showed about 10.5% errors (requests
    timing out behind the DB). The heavy query is still the cause.
- Limitations:
  - Connection headroom is tight. Client backends peaked at **40 of
    max_connections=45** and showed no "too many clients" errors (log check: 0).
    A decoy deploy during this fault could hit the limit. The E9-era
    noise is best-effort, so that would not error the run, but it could add a
    connection-exhaustion symptom.
  - n=4, and the other faults were not rerun after this change. The change only
    affects this fault's injector.

### E11. Agent on 3 hand-picked faults, GLM-5.3-flash via OpenRouter — **PENDING**
- No run has happened, so there is no number. The user will run it with a separate agent. Plan, controls and the honesty
  rules are in docs/handoff.md ("FIRST THING") and ADR-0014. Required fields when
  filled: commit sha, exact command, model and provider per incident (Relace
  fp4 / Morph fp8), tokens, measured `cost_usd`, wall time, reports verbatim in
  `evidence/`, and every incident including failures.

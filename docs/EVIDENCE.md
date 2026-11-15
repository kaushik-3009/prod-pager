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

### E11. Live OpenRouter investigations in the cloud (2026-11-10)

- Model: `z-ai/glm-5.3-flash`. Providers were pinned separately to Morph and
  Darkbloom; standalone tool-call smokes also exercised Relace. Endpoint metadata
  advertised Morph fp8 and Relace/Darkbloom fp4. The responses name providers;
  quantization is catalog metadata, not independently attested by each response.
- Host: Linux x86_64 cloud container, five available CPUs, about 33 GiB exposed
  memory, rootless Docker 29.9.2 without cgroup enforcement. The committed Compose
  CPU/memory settings remain configured but cannot be assumed enforced. This is
  not the default laptop hardware above. Python 3.12.14, Go 1.27.3; k6 0.54.0 for
  all measured incident runs. k6 2.3.0 is supported after removing the obsolete
  `--no-summary` option and was used for the subsequent UI validation setup.
- Sources: original Morph run `bd38808d22daeb0f540221cb3de808d6196f051a`
  (clean at start); Morph certificate contingency
  `af2abbe554a3f757286be892c13af06595738e81` (dirty helper/docs changes);
  original Darkbloom run `4bfca8143712cee0e538e70617439593180eea53`
  (clean at start); labeled retry has its full SHA and dirty state in the
  committed summary. Later changes add accounting, setup portability, failure
  handling and audits; Go services, prompts, tools, budgets, fault definitions
  and alert thresholds were not changed for these runs.
- Raw records: [full run archive](../evidence/m3-cloud-20261110.tar.gz),
  [machine-readable summary](../evidence/m3-cloud-20261110.summary.json),
  [verification output](../evidence/m3-cloud-checks.log), and
  [Grafana screenshot](../evidence/m3-cloud-grafana.png). Archive contents include
  manifests, incident results and ground truth, every transcript/report/error,
  k6 output, the invalid preflight, provider smokes and the initial Relace 429,
  endpoint metadata, system details, and the cloud launcher used for the original
  checkout. Ground truth was read only for post-run scoring, not sent to the model.

#### Commands and controls

Working directory `/workspace/prod-pager`; use the cloud routing setup in
[CLOUD.md](CLOUD.md). The original checkout did not yet support
`PAGER_COMPOSE_FILE`; its outside-checkout launcher selected the rendered
Compose base. The launcher is preserved in the archive. Exact commands:

```bash
export PATH=/workspace/.tools/go/bin:/workspace/.tools/k6-v0.54.0-linux-amd64:$PATH
export PAGER_COMPOSE_FILE=/workspace/prod-pager/runtime/cloud-base.json
.venv/bin/python -u /workspace/environment-setup/run-bench.py run --faults flag-new-pricing,db-missing-index,queue-poison-message --reps 1 --seed 41 --agent llm --backend openrouter --providers morph --out runs/cloud-m3-morph
.venv/bin/python -u scripts/run_matched_agent.py --manifest runs/cloud-m3-morph/manifest.json --only provider-cert-expired --append-fault provider-cert-expired --provider morph --out runs/cloud-m3-morph-tls
.venv/bin/python -u scripts/run_matched_agent.py --manifest runs/cloud-m3-morph/manifest.json --only flag-new-pricing,queue-poison-message,provider-cert-expired --append-fault provider-cert-expired --provider darkbloom --out runs/cloud-m3-darkbloom
.venv/bin/python -u scripts/run_matched_agent.py --manifest runs/cloud-m3-morph/manifest.json --only flag-new-pricing --provider darkbloom --out runs/cloud-m3-darkbloom-flag-retry
```

The appended certificate case uses seed 41 and is explicitly additional. The
Darkbloom flag/queue specifications preserve the original recorded seeds, loads,
noise and injection offsets; its certificate specification matches Morph's
contingency. The known database detection miss was not repeated. Hold 20 s,
detection timeout 360 s; default prompts/tools/runbooks and budgets: 30
investigative calls, 1,500,000 input tokens, 120,000 output tokens, plus the
existing forced-final call. Retries are bounded at three HTTP attempts per model
call, 180 s per request, exponential backoff starting at two seconds. Incident
attempts are never silently rerun. See [ADR-0015](ADR/0015-cloud-provider-validation.md).

#### Every incident outcome

| Provider | Fault | Detection | Agent status | Valid cited report | Strict service + mechanism match | Parsed model responses | Parsed-response USD |
|---|---|---|---|---|---|---|---|
| Morph | flag-new-pricing | detected | budget_exhausted | yes | yes | 31 | 0.00602007120 |
| Morph | queue-poison-message | detected | budget_exhausted | yes | no | 31 | 0.00974128518 |
| Morph | db-missing-index | undetected | not run: no page | no | — | 0 | unknown / no response |
| Morph | provider-cert-expired | detected | complete | yes | yes | 13 | 0.00417442608 |
| Darkbloom | flag-new-pricing | detected | crashed | no | — | 1 | 0.0002018214 |
| Darkbloom | queue-poison-message | detected | crashed | no | — | 3 | 0.00025983837 |
| Darkbloom | provider-cert-expired | detected | crashed | no | — | 8 | 0.00029727918 |
| Darkbloom | flag-new-pricing (retry) | detected | crashed | no | — | 0 | unknown / no response |

Totals: **eight benchmark attempts**, seven detected, one undetected;
**three valid cited reports**, all Morph; **two strict root-cause matches** and
one wrong mechanism. These field matches are not an M4 score: design I7 scores
budget exhaustion as incorrect. Two reports were budget-exhausted and one completed
normally. Darkbloom produced no report in four attempts. Its original flag run
crashed on malformed HTTP 200 JSON; queue and certificate investigations
exhausted their three attempts on upstream HTTP 429. The single labeled flag
retry after the parser fix also exhausted three attempts on 429. No further
incident retries were performed. These failures are not diagnosis misses scored
as if a report existed.

The separate no-model preflight under `runs/cloud-validation-flag` was invalid:
k6 2.3 rejected `--no-summary`, so the health gate saw no traffic. It is retained
as an additional ninth harness attempt, not folded into the model sample.
The original missing-index case was valid but did not page within 360 seconds;
no model was called. The faster/unrestricted cloud host did not exhibit a
measured gateway latency burn. The certificate fault adds a third diagnosis
mechanism without changing that failed detection result or tuning thresholds.

For the three Morph reports, measured investigation wall times were 43.3,
122.1 and 124.6 s (flag, queue, certificate); detection latencies were 63.1,
38.1 and 31.2 s. Token counts, cache reads, per-call providers, tool errors and
all failure details are in the summary/archive. The queue report identified
`worker/consumer_stalled`; ground truth was `worker/poison_message`. Report
validity and correct diagnosis are separate outcomes. Remediation quality was
not scored as an M4 benchmark.

#### Verification and limits

- `make test-unit`: Go tests passed, **87 Python tests passed**, Prometheus rule
  tests passed. A test-only `group_eval_order` fixed a reproduced annotation
  timing flake; before the fix 7/8 isolated checks passed, after it 8/8 passed.
  Alert definitions, thresholds and expected assertions were unchanged.
- `make test-agent`: **80 passed**, including a real-transcript replay. All three
  completed Morph reports also replayed offline with matching report and status.
- `make lint`, `make typecheck`, and explicit Ruff checks for scripts passed.
- Full integration passed request/payment/queue flow, metrics, cross-service
  traces, correlated logs, critical inventory alert delivery and resolution.
  The final smoke passed again after cloud configuration changes.
- Grafana UI and the local presentation were browser-checked; details are in
  verification output. Services were stopped after validation.
- All displayed costs are sums of `usage.cost_usd` in parsed successful
  responses, **not an assured total bill**. Failed/unparsed requests can be
  billable and legacy runs did not record HTTP attempt counts. The crash sums
  are partial. The corrected backend records successful request attempt counts,
  and audits flag missing telemetry or retries as billing uncertainty.
- The parser fix has focused malformed-response regression coverage. The live
  retry was blocked by provider quota, so it does not prove a recovered full
  Darkbloom investigation. The standalone Darkbloom smoke did pass.
- Three hand-picked reports, differing source/support revisions, provider
  quantization and unpinned temperature do not support an accuracy rate or a
  general provider ranking. Cgroup-sensitive fault behavior remains unverified.
- The existing forced-final policy can exceed the investigative call count by
  one. Hard dollar caps and strict total-call enforcement remain outstanding;
  the full design I7 guarantee is not claimed.

The narrow M3 report/replay exit is met with the three Morph reports. Provider
stability, general diagnostic accuracy, M4 scale and remediation remain open.

## E12. Release guardrails, reproducibility and security checks (2026-11-11)

**Scope:** release-candidate code through `bf5873274e2251e1f7361db287557c42b2c55a24`.
This entry is about engineering checks, not model quality or completed M4/M5/M6
exits. The reporting-only extension at `e5b129a` subsequently passed 121 Python
tests; its receipt is included separately. Per-check source scopes and exact commands are in
[RELEASE_VALIDATION.md](RELEASE_VALIDATION.md); retained outputs are in
[`evidence/release-checks-20261111.tar.gz`](../evidence/release-checks-20261111.tar.gz).

**Machine/config:** managed Linux x86_64, five available CPUs, approximately
33 GiB host memory; local Docker 29.9.2, Go 1.27.4, Python 3.12, uv 0.13.5.
Cloud Compose proxy exclusions are described in CLOUD.md. Container resource
limits remain specified, but this nested daemon does not enforce all cgroup
controls. These are synthetic lab checks, not a production capacity result.

- `make test-unit` on the explicitly documented dirty pre-release tree passed
  Go, 116 Python tests and promtool. The later `.venv/bin/pytest -q` on code
  committed as `bf58732` passed **120 tests**; the extra checks exercise a
  nested deadline, worker timeout and a latched provider circuit.
- GitHub CI and integration passed at PR head `cdb69ec`; receipts link the
  actual run IDs. These precede the later container-base and guard changes.
- Local `pagerbench reset` then `make test-integration` passed on the supported
  Alpine 3.24 image built from `b7dfd20`-equivalent code. It verified request
  flow, telemetry, an eight-service trace, correlated logs, and inventory
  stop/page/restart/resolution. This is one functional check, not a latency
  distribution. Raw timings remain in the receipt.
- `govulncheck@v1.9.0` on Go 1.27.4 reported zero reachable vulnerabilities and
  two uncalled findings in required modules. The preceding CI failure identified
  a newer standard-library advisory; the toolchain was patched instead of
  suppressing it. Python dependency auditing and secret scanning passed in the
  referenced CI. These are point-in-time checks, not a security guarantee.
- The local static portfolio was built, link-checked and browser-checked. Public
  hosting remains unverified: GitHub Pages management and repository creation
  returned integration-permission errors. No private repository visibility was
  changed, and no public URL or TLS deployment is claimed.

The investigator remains read-only; the separate `pagerops` package is the
writable local operator boundary. Request recovery, call ceilings, citations,
HMAC approval integrity, stale/expired actions and concurrency have offline
coverage. Live remediation and the larger matched campaign still require their
own evidence. Cost reservations depend on documented provider-price bounds;
failed requests can be billable and are never silently treated as free.

## E13. Serial and paired-process engineering pilots (2026-11-11)

**Scope:** two distinct one-physical-incident cohorts, not an accuracy benchmark.
Raw artifacts, including all condition transcripts, invalid submissions and
request ledgers, are in [m4-pilots-20261111.tar.gz](../evidence/m4-pilots-20261111.tar.gz).
The [machine-readable summary](../evidence/m4-pilots-20261111.summary.json)
retains source/configuration scopes and every condition. Checkpoint databases
are omitted; immutable single-prompt request bundles, response transcripts and
actual outcomes are retained. Hardware
and cloud routing are as in E12. Neither pilot is pooled into the formal run.

Commands (with the CLOUD.md tool paths and `PAGER_COMPOSE_FILE`):

```bash
.venv/bin/python -u -m pagerbench bench --faults flag-new-pricing --reps 1 --seed 73 --budget-usd 1 --out runs/m4-pilot-20261111
.venv/bin/python -u -m pagerbench bench --faults provider-cert-expired --reps 1 --seed 74 --budget-usd 1 --parallel-conditions 2 --out runs/m4-parallel-pilot-20261111
```

The serial pilot records `e98875a` with a dirty working tree containing release
workflow/documentation work, and the earlier Go 1.27.3 SUT build. The paired
pilot records `bf58732` with documentation work pending; it uses the Go 1.27.4 /
Alpine 3.24 image. The pure offline reporting extension at `e5b129a` was added
while the paired pilot ran; inference prompts, tools and budgets were unchanged.
Both pilots use the six declared model/strategy conditions, 30 total calls,
120-second investigation deadline, 4096 maximum output tokens, bounded request
size and a $1 reservation limit. Their original schema-hash metadata covered
the evidence registry and omitted the report tool; `a000398` corrects that
metadata for the subsequent formal run. Original pilot manifests are preserved.

| Cohort | Physical detection | Complete cited reports | Invalid report outcomes | Deadline outcomes | Strict RCA / six conditions | Remediation / six conditions |
|---|---|---|---|---|---|---|
| Serial flag | Detected in 68.1 s | 4 | 1 | 1 | 4/6 | 3/6 |
| Two-observer certificate | Detected in 32.0 s | 3 | 2 | 1 | 3/6 | 3/6 |

All incomplete outcomes stay incorrect in RCA scoring. The flag single-prompt
Claude submission put prose into evidence-ID fields; citation validation
rejected it. The paired baseline failures and the GLM no-runbook deadlines are
retained, not repaired or relabeled as valid reports. There was no campaign
abort in either pilot. A successful process path does not imply successful
model diagnosis or six-observer performance.

The serial request ledger contains 58 measured requests and one unknown request:
$0.04332594123 parsed charges and a retained $0.01 reservation. The paired ledger
contains 61 measured requests and one unknown request: $0.0437065992 parsed
charges and a retained $0.01 reservation. These are distinct from assured billed
totals. Costs, tokens, report fields and any uncertainty remain available per
condition; failed/deadline requests must not be treated as free.

The pilots establish engineering observations on two selected faults, with
source, fault, order and concurrency differences. They support no model ranking
or general success-rate claim. The formal 100-attempt run has its own
[prospective protocol](M4_PROTOCOL.md), clean source manifest and future evidence
entry; starting that run does not establish its completion.

### E13a. Aborted six-observer scale cohort and provider recheck

The prospective scale command in M4_PROTOCOL.md started at clean
`a000398e9b0d7a7e1a890956a6246c60177c286d`, 2026-11-11 08:17:29 UTC.
Its [complete retained archive](../evidence/m4-aborted-p6-20261111.tar.gz)
contains the 100-case plan, all 600 planned scorecard rows, actual artifacts and
request ledger. One queue-poison physical incident was injected and detected
in 44.0 seconds. All three Morph conditions crashed on upstream HTTP 429.
Claude's no-runbook condition completed; its single-prompt condition failed
validation and its tool agent exhausted the budget. These results are retained
as failures where appropriate; they are not replaced with later observations.

After all six first-case rows were persisted, the operator sent SIGTERM to the
owned campaign process. It stopped gracefully: the second physical attempt was
cancelled **before injection**, six condition rows were not started, and the
remaining 98 physical cases were unrun. The scorecard records `cancelled`;
`make` reported the underlying exit 130. No campaign children remained.
The ledger retained $0.037734 measured response charges and $0.03 in unknown
request reservations. This is not a completed 100-case benchmark or an assured
invoice total.

A fresh one-attempt, 1024-output-token `record_value` tool check subsequently
succeeded for Morph and Relace; Darkbloom returned 429. The upstream response
says the GLM endpoint is temporarily rate-limited and does not establish why.
Six concurrent observers are a plausible contributor, not a proven cause.
Amendment A prospectively declares a new two-observer cohort and requires both
cohorts to be reported without pooling away failures. Neither smoke success nor
starting the amended run establishes successful investigation or M4 completion.

### E12a. Static deployment image security patch (2026-11-11)

The digest-pinned Nginx static image was exported with `docker save` and scanned
without a Docker socket using checksum-verified official Trivy 0.76.2:
`trivy image --input /tmp/pager-portfolio-image.tar --scanners vuln --severity HIGH,CRITICAL --format json`.
The original scan found **12 package findings** (one critical, eleven high;
ten distinct CVEs). These establish package presence, not exploitability.
A separate candidate upgrades packages using Alpine's signed repositories and
an optional BuildKit CA secret, without disabling TLS verification. It passed
`nginx -t` with network disabled and scanned with **zero HIGH/CRITICAL findings**
using the same database (updated 2026-11-10T19:01:23Z). This does not claim zero
vulnerabilities at other severities or future dates.

Before/after machine-readable receipts, exact affected installed package
versions, verified tool checksum and both image IDs are in
[static-image-security-20261111.tar.gz](../evidence/static-image-security-20261111.tar.gz).
The candidate was built from the preceding static bundle; the lab SUT and live
investigator were untouched. Final UI deployment needs a fresh build and scan.
The base image is digest pinned, but `apk upgrade` intentionally selects current
signed security updates: Docker build cache can retain an older layer. Use a
fresh no-cache build, retain its resulting image ID and rescan before deployment.

The actual rebuilt/running portfolio image was then checked at 08:30:58 UTC:
`sha256:40d065afed415d42e77dd0c12f9df76c57675f41ba7c6c30ea9383dd6328bf22`.
The same Trivy database with `--skip-db-update` again reported zero HIGH/CRITICAL
findings. Its receipt and selected runtime settings are included in the same
archive. The running image matched the scanned ID, used UID 101, a read-only
root filesystem, dropped capabilities and a loopback port; HTTP 200 carried
the configured content, framing, MIME and referrer headers. Public TLS remains
unverified. Chromium checked all three recorded evaluation cohorts on that
running server with no page errors. At 390 px viewport width all six M3 reports
fit within their 348 px panels after correcting a min-content grid overflow;
page-level width alone had failed to reveal the clipped nested panels.

### E14. Two-observer campaign checkpoint: funding stop (2026-11-11)

**Partial, not the 100-attempt exit.** The amended cohort began at 08:29:51 UTC
from clean `49debac6be322608c1f9900305ac857c4f2268bd`. Its immutable
[funding-stop archive](../evidence/m4-funding-stop-20261111.tar.gz) and
[interim report](M4_REPORT.md) retain the plan, all 600 scorecard rows, observed
transcripts, reports, first contexts, immutable single-prompt inputs and request
ledger. The archive SHA-256 is
`dc1430557b2b56fa0609554ab07092be96d642c6ea461b405129e493c77167ce`.

The manifest records Linux 6.18.57, x86_64 and glibc 2.41. The controller receipt
records the same running machine at checkpoint time: five logical/affinity CPUs
and `MemTotal: 34906004 kB`. The CPU model was not captured at launch. The
actual cloud Compose configuration is retained as `controller/cloud-base.json`;
this is not a validation of the original 8 GB laptop resource profile. A
checkpoint checkout at `abf5859` includes later operator, documentation,
packaging and offline-analysis work. Its investigation, benchmark, SUT, alert,
load and runbook paths have no differences from the launch source; the
controller receipt lists the checked paths. Do not call the whole later
checkout the original commit.

The exact launch settings were:

```bash
export PAGER_COMPOSE_FILE="$PWD/runtime/cloud-base.json"
export PYTHONUNBUFFERED=1
make bench BENCH_ARGS='--faults portable --reps 5 --seed 20261111 --budget-usd 10 --max-llm-calls 30 --deadline-s 120 --parallel-conditions 2 --out runs/m4-release100-p2-20261111'
```

Twenty portable fault types × five repetitions planned 100 physical attempts
and six paired conditions each. Each condition had a 120-second deadline,
30 total model calls, 4096 output tokens and a 64 KiB request envelope. The
per-request/per-investigation reservation assumptions differ by model:
GLM $0.01/$0.30 and Haiku $0.015/$0.45. Equal call and time ceilings are not
equal dollar budgets. These controls depend on advertised prices and are not
assured invoice ceilings. Amendment A, exclusions and timing limitations remain
in [the prospective protocol](M4_PROTOCOL.md).

At case 076, five conditions returned HTTP 402 for insufficient available
account credits. This was external to the local $10 campaign reservation;
provider routes shared that account funding. No output limit, model or route
was changed to repair a measured condition. The operator sent SIGTERM to the
identity-verified campaign parent. Cleanup completed, no revert error was
recorded, the scorecard says `abort_reason: cancelled`, and `make` reported exit
130. The exact signal timestamp was not separately captured; the controller
stop receipt was written at 17:26:55 UTC. Case 077 was cancelled during
pre-injection preparation, with `injected_at: null`, `status: error` and all six
conditions not started.

The snapshot contains 77 injected attempts: 74 detected and three undetected
(`db-connection-hog`, indices 043, 045 and 067). Together with the one
pre-injection cancellation and 22 unrun attempts, these account for the entire
100-attempt plan. The 74 detected attempts produced 444 observed condition
invocations: 225 complete, 97 budget-exhausted, 23 deadline-exceeded, 92 failed
and seven crashed. Two crashes were upstream Anthropic 429s in case 052; five
were the 402 outcomes in case 076. Successful parsed responses occurred between
the 429s, consistent with the observed circuit reset. These are counts of
terminal invocations, not all underlying HTTP requests or independent faults.
Per-condition RCA, report-validity, action-proposal and coverage counts are in
the interim report. A potentially harmful proposal is a scorer classification;
the read-only investigator executed no remediation.

The ledger retains 4,945 measured response entries totaling $3.72502289511 and
30 unknown entries retaining $0.325 in reservations. Those reservations are not
confirmed charges, and parsed response amounts are not an account invoice.
Account billing totals are deliberately outside this evidence. The report
separates cost-state coverage and billing uncertainty rather than treating
missing or failed requests as free.

`archive-manifest.json` records original and archived SHA-256 values. Fifteen
shareable files replace only key-management URL identifiers; original local
primary artifacts remain unchanged. Actual checkpoint/request databases and
SQLite sidecars are omitted; `budget.sqlite` and the immutable baseline JSON
request bundles are retained. One legitimate raw transcript exceeds 16 MiB;
the site scanner retains and checks it under a bounded 32 MiB member limit.
The archive contains 4,859 members, including controller configuration, log,
paused container image IDs and derived failure analysis. The separate
`supplemental/worker-container-stderr.log` capture supports the report's bounded
logging-gap observation; it was never included in investigator inputs. The
archive does not contain operator signing keys or API credentials.

Analysis was offline:

```bash
.venv/bin/python scripts/analyze_campaign.py runs/m4-release100-p2-20261111 \
  --out runtime/m4-funding-stop-analysis.json
```

Observation categories overlap and can include corrected submissions. The
incomplete, uneven fault-family sample, shared live observations, one host,
provider availability and conditional price assumptions prevent a general model
ranking or production accuracy claim. This checkpoint does not complete M4,
M5 recovery or M6 improvement validation. Any funded same-identity continuation
must preserve this snapshot, verify the frozen environment and skip every
existing physical folder, including the cancelled attempt. Unknown requests and
failed cases are never retried to replace their results.

### E15. Liquid decision check and MiMo tool compatibility (2026-11-14)

These are compatibility checks, not diagnostic benchmark results. They ran on a
managed Linux x86-64 environment exposing five CPUs on an AMD EPYC 9V74. The
follow-up checkout was dirty at collection; its base commit was
`d5f6423022503678b2fc0eed25956b67081cbe37`. The archive contains source snapshots
collected after the calls, not proof that those bytes were identical at each
call. Their SHA-256 values at collection were `45ba098d15d418ed1e6b19dd69046fea37429a7221f664bfce5509c288a153e6`
for `agent/pageragent/decision.py` and
`ab38140304104ee5d0588395c00d365543dff216135bf35de67875b30e4f483f` for
`agent/pageragent/openrouter.py`.

The three Liquid checks used the same existing report and cited transcript from
`/workspace/prod-pager/runs/m4-release100-p2-20261111/conditions/glm-tool_agent/incidents/004-notifications-timeout-config/agent`.
They each made one request to OpenRouter's alpha Decisions endpoint, requested
`liquid/d1.1` with Liquid routing and no fallback, and used a conditional $0.005
reservation. The command below was run once for each of the three output names
`decision-compat-20261114`, `decision-compat-v2-20261114`, and
`decision-compat-v3-20261114`, with client fixes between runs:

```bash
PYTHONPATH=agent:bench /workspace/prod-pager/.venv/bin/python -m pageragent.decision \
  --agent-dir /workspace/prod-pager/runs/m4-release100-p2-20261111/conditions/glm-tool_agent/incidents/004-notifications-timeout-config/agent \
  --out runs/decision-compat-v3-20261114 --live
```

Each journal records a parsed provider charge of $0.00003656, not an invoice.
The first two outcomes are retained as invalid responses: the first has no saved
response body, and the second saved an HTTP 200 response that the client rejected
because it returned the canonical model version rather than the requested alias.
After accepting the exact verified canonical version, the third succeeded with
`liquid/d1.1-20261027`, provider Liquid, 1,828 input tokens and zero output tokens.
Its advisory choice was `supported` (0.9308953803160924 versus
0.06910461968390755 for `needs_more_investigation`), with reported confidence
0.8617907606321848. Confidence is decision concentration, not measured accuracy
or calibration. Six cited evidence IDs were included; at least one evidence item
was excerpted, so the state was marked partial. The source report and transcript
hashes recorded in the review are respectively
`e8142059ba42fa2206b8d4ecbe4566ff51d3b64135d830bca94c07190d8a407c` and
`8f9ac430843fc839d30f37fbfa39005e68dcff12ea128c26199d52642688e58c`.
The first response body cannot be recovered from its journal.

The MiMo check was a single tool-call smoke test: `xiaomi/mimo-v2.6-flash`,
provider order `darkbloom,xiaomi,deepinfra` with fallback, medium effort, at
most 1,024 completion tokens, one attempt and a $0.011 conditional request
reservation against a $0.02 limit. The recorded Darkbloom response called
`record_value` with `value: ok`; its parsed usage was 93 input and 32 output
tokens and $0.0000180774. The exact inline command was not retained, so the
result and budget ledger establish the recorded outcome but do not provide a
fully reproducible invocation.

The raw compatibility artifacts and public documentation receipts are in
[`evidence/decision-compat-20261114.tar.gz`](../evidence/decision-compat-20261114.tar.gz)
(SHA-256 `abca674caba90bba9ad9f297bb3607fef4046d1c85fb7280525cb5f8390de7a1`).
Its manifest records original and archived hashes; `Set-Cookie` headers were
removed from the shareable HTTP receipts. Members were checked using the site
secret policy and 32 MiB member limit. Public documentation describes the
[Decisions API](https://openrouter.ai/docs/client-sdks/python/sdks/decisions/README.md)
and [Liquid adapter](https://openrouter.ai/docs/guides/community/multimodal-decisions.md);
the retained GET receipts document access at collection time. These single-case
checks do not establish reliability, accuracy, calibration, or provider billing
beyond the parsed response amounts, and no remediation was executed.

### E16. Twenty-fault reference and shadow decision study (2026-11-14)

**Completed 20-case reference; historical 100-attempt cohort remains incomplete.** The scope and
pre-outcome selection are in [the protocol](MIMO20_PROTOCOL.md); the follow-up
[report](MIMO20_REPORT.md) distinguishes this study from the unfinished original
100-attempt campaign. The new controller runs from clean
`1b75219b48802d5bd0638b45d900024d0277e633` in an isolated source worktree,
with the original cloud Compose file and existing SUT images on Linux x86_64,
5 visible CPUs and 34,906,004 KiB host memory. A runtime receipt
records certificate-path wiring to the existing mounted PKI before any
certificate fault, with no code change. Hardware and image IDs are retained in
`provenance/operator_runtime.json` under the new run.

The immutable selection covers 20 specifications, one per portable fault family,
with three MiMo conditions and 60 reused historical GLM condition rows. There
are no new Haiku calls. Selection SHA-256:
`37465edd8a343ce30b7a58c1df11e81a53715c4c106969c18fd5b3eeaf5035d4`.
MiMo completed 20 physical attempts, all detected, without recorded revert errors.
The 60 condition outcomes were three complete, six failed and 51 deadline-exceeded.
This is a targeted, noncontemporaneous matched-spec study, not a 100-attempt exit.

The separate Liquid batch has completed over the 20 selected historical GLM
tool-agent paths: 10 reports were present and reviewed, and 10 missing reports
were skipped without model calls. The decision client/controller match the
implementation introduced in `1b75219`; this batch ran from the development
worktree with unrelated uncommitted presentation edits. Exact command:

```bash
PYTHONPATH=agent:bench /workspace/prod-pager/.venv/bin/python scripts/review_campaign.py \
  --selection runtime/liquid-glm20-selection.json \
  --out runs/liquid-glm20-20261114 \
  --prior runs/decision-compat-20261114/request.sqlite \
  --prior runs/decision-compat-v2-20261114/request.sqlite \
  --prior runs/decision-compat-v3-20261114/request.sqlite --live
```

All 10 typed assessments were `supported`. Six reports matched both primary
service and mechanism fields; four earned strict RCA success. The strict score
also requires `complete` investigation status: two reports with matching fields
were `budget_exhausted`. Thus the six strict failures are not six incorrect
diagnoses. Four reviewed reports had at least one diagnostic field mismatch.
This is a comparison of different criteria, not a calibrated false-positive
rate: Liquid received only the report and bounded cited evidence, never truth.

Of the four field mismatches, three used broader mechanism labels
(`config_regression` or `code_regression`), while the fourth named `postgres`
instead of primary service `inventory` for lock contention; the latter passes
the scorer's alternative-service field check. The gateway narrative still
describes the observed rate-limit setting and traffic. Do not equate these
taxonomy/completion differences with four unsupported narratives. The follow-up
report retains this distinction alongside the exact field counts.

The 10 reviews reported $0.00044878, or $0.00055846 cumulatively including the
three compatibility calls from E15. No retry or remediation was performed.
The raw batch retains request/response/review JSON, each request journal, the
batch ledger and manifest. Manifest SHA-256:
`3e93f9d7b6e8f8bf527203d9fc29fd3d091f64aa68a5913b6a7d963a1732ce19`;
batch selection-settings SHA-256:
`5f31d0f5317792c4978a7d9dde273875ca8a71dd4c3f22c4dbd8319a4413c266`.
The completed receipts follow.


**Completed MiMo reference results.** The clean controller receipt records:

```bash
env PATH=/workspace/.tools/go/bin:/workspace/.tools/k6-v2.3.0-linux-amd64:$PATH \
  PYTHONPATH=bench:agent PAGER_COMPOSE_FILE=/workspace/prod-pager/runtime/cloud-base.json \
  /workspace/prod-pager/.venv/bin/python -u scripts/run_reference_campaign.py --execute \
  --source /workspace/prod-pager/runs/m4-release100-p2-20261111 \
  --selection runtime/mimo20-selection.json --price-snapshot runtime/provider-prices-20261114.json \
  --out runs/mimo20-reference-20261114
```

The 20 physical attempts were detected, and no revert error was recorded.
Each condition has 20 observed investigations. Tool agent and no-runbooks each
had 20 deadlines, zero valid reports and 0/20 strict RCA. Single prompt had
three complete, six failed and 11 deadlines; three reports were valid, three of
three had the primary service, one of three had the mechanism, strict RCA was
1/20 and remediation 3/20. Strict RCA includes completion status; it is not
simply a diagnostic-field check. All failed and deadline outcomes remain in the
denominator. Physical detection latency had nearest-rank p50 44.1 s and p90
68.1 s across 20 cases. Do not use the single-prompt scorer's zero-valued
timeout initial states as measured zero-duration investigations.

There were 281 parsed responses, 240 reported by Darkbloom and 41 by Xiaomi.
Their parsed charges total $0.148494375216; the ledger retained 51 unknown
request reservations totaling $0.561, with no outstanding reservation or 402
stop. Unknown charges are not zero and parsed charges are not an invoice.
Per-condition tokens, cost coverage, request counts and failure observations
are in the [follow-up report](MIMO20_REPORT.md) and archived analyses.

The additional Liquid shadow batch examined the 20 selected MiMo tool-agent
paths: all 20 lacked reports and **no new decision calls were made**. The
historical GLM batch above remains the only set of ten completed shadow reviews.
This yields no evidence about Liquid's assessments of MiMo reports.

Offline analysis commands, run after completion:

```bash
PYTHONPATH=bench:agent /workspace/prod-pager/.venv/bin/python scripts/analyze_reference.py \
  --old /workspace/prod-pager/runs/m4-release100-p2-20261111 \
  --new /workspace/prod-pager-bench20/runs/mimo20-reference-20261114 \
  --selection runtime/mimo20-selection.json --decision-batch runs/liquid-glm20-20261114 \
  --out runtime/mimo20-comparison.json
PYTHONPATH=bench:agent /workspace/prod-pager/.venv/bin/python scripts/analyze_campaign.py \
  /workspace/prod-pager-bench20/runs/mimo20-reference-20261114 \
  --out runtime/mimo20-failure-analysis.json
```

Raw reference evidence is in [mimo20-reference-20261114.tar.gz](../evidence/mimo20-reference-20261114.tar.gz),
SHA-256 `7163f54a1ae47eaf50f3caecaca3b30c814b1cb9a62e602888f136e4c4cc92a3`.
It has 681 indexed content files; readback found zero hash mismatches, zero
redacted members and no site-policy secret finding. The largest member is
2,146,417 bytes, below the 32 MiB member limit. The archive contains the
controller log and both offline analyses. The separate
[decision-study-20261114.tar.gz](../evidence/decision-study-20261114.tar.gz),
SHA-256 `b85dd625e2b86b29c1b02f2dad45c227246ba90e45bbc1f972a49fe02f7226a0`,
contains both decision batches; its 48 indexed content members also passed
readback hashes and the site secret policy. The limited, noncontemporaneous
selection and all provider and billing uncertainty remain material.

### E17. Guarded rollback and crash recovery (2026-11-14)

Three sequential local attempts exercised the `orders-bad-deploy-pricing` lab
fault. They are retained together in
[`evidence/m5-rollback-20261114.tar.gz`](../evidence/m5-rollback-20261114.tar.gz),
SHA-256 `0df53765ea5df0bfec3ba1c84dd190bcdfccd48228eb09c2144909c2e39ebef1`.
The archive contains 64 members, including its manifest; all 63 indexed content
hashes matched on readback, no URL identifiers required redaction, and the site
secret scan found no matches. The largest member was 449,659 bytes. Checkpoint
and private approval databases, tokens and keys are excluded.

| Attempt | Investigator outcome | Ledger |
|---|---|---|
| 64 KiB envelope | `budget_exhausted`; no report or action. The 66,225-byte envelope exceeded the 65,536-byte cap after 21 parsed calls and 101.9 seconds. | 21 measured calls, $0.00961729956 |
| 96 KiB envelope | `deadline_exceeded`; no report or action. After 29 parsed calls and 38 tool calls, the final call started at about 91.7 seconds and was interrupted at 120 seconds. | 29 measured calls, $0.01129282209, plus one $0.011 unknown reservation |
| 96 KiB, 60-second finalization reserve | Valid cited report with status `budget_exhausted`; 28 parsed calls, 36 tool calls, 94.0 seconds. Explicit acknowledgement permitted operator review. | 28 measured calls, $0.01112929389 |

The three ledgers therefore retain $0.03203941554 in measured response costs
and one $0.011 unknown reservation, or $0.04303941554 charged-or-reserved.
These are local parsed amounts and conservative reservations, not an invoice.
The reserved-finalization attempt ran on the clean recovery checkout at commit
`262cfee54269518c7b34c953afc66e7b53dfc7cf`, with GLM 5.3 Flash through the
`morph,relace,darkbloom` allowlist, 30 calls, a 120-second deadline, a 98,304-byte
request envelope, a $0.011 conditional request bound and $0.33 ledger cap.
`allow_budget_exhausted` was explicitly true. Its retained manifest and
preflight record the settings and budget gate; the raw controller log records
the execution. The recorded command, from the recovery checkout, was:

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

This is a separate M5 configuration, not a change to the 20-case benchmark or
M6 profile.

Post-run comparison against the separate ground truth found the report's cited
evidence and schema valid and its `orders` service, `code_regression` mechanism
and `rollback/orders` proposal matched the fault's fields. The investigator was
**not complete**: under the benchmark's completion rule, strict RCA and
remediation correctness remain false despite those field matches. The offline
assessment is retained as `reserve/provenance/report-assessment.json`; truth was
not supplied to the investigator or approval workflow.

A local browser approved the proposal as **automated demo operator**, not a
human. After the approved rollback and ledger write, the executor deliberately
exited with code 77 before completing its action journal. The parent reopened the journal, observed `executing`, verified the approved
version/configuration and action ledger marker, then reconciled the action as
`executed`; a duplicate execution was rejected. The executor was not restarted. With load still running, the lab health gate passed after
170.19 seconds. The runner's result records no revert error. This single
controlled demonstration supports the local approval, recovery and
reconciliation workflow only; it does not establish production MTTR, autonomous
remediation, human approval or completed-investigation accuracy.

### E18. Finalization-reserve pilot (2026-11-14)

A targeted two-fault follow-up compared the original zero-second finalization
reserve with a 60-second reserve. The selection was made after observing MiMo
reference deadlines, so this is not a blind benchmark. The pilot used source
commit `262cfee54269518c7b34c953afc66e7b53dfc7cf` (clean), Linux x86_64,
kernel 6.18.57, glibc 2.41. The manifest did not capture a CPU model. Original
specification indices 0 and 4 were replayed with two concurrent tool-agent
conditions on each physical fault. They used the same MiMo model, approved
provider order, runbooks, prompt/tools, 30-call limit, 120-second deadline,
4096-output-token limit, 64 KiB envelope and one HTTP attempt per request.
Both physical attempts detected at 46.1 s and recorded no revert error.

The exact launch command, run from `/workspace/prod-pager-finalization`, was:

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

All four investigations ended `deadline_exceeded` without a report. Both
reserve conditions therefore had 0/2 ordinary completions, 0/2 valid reports,
0/2 strict RCA and 0/2 remediation matches; the observed difference for each
is zero. In both 60-second-reserve cases the transcript records a
`time reserved for final report` budget marker followed by a request intent,
which was interrupted by the outer deadline. This does not establish that the
reserve can interrupt an in-flight request or guarantee a final report. No
report-submission attempt was recorded. A strict failure from an absent report
is not evidence that an unseen diagnostic field was incorrect.

The shared ledger recorded 23 measured parsed responses totaling
$0.010829647224 and four unknown reservations totaling $0.044, with no
outstanding reservation and no 402 stop. Parsed responses named Darkbloom 21
times and Xiaomi twice. Every investigation had an interrupted request, so all
four have uncertain billing. These are response costs and reservation bounds,
not a reconciled invoice. Before the pilot, the saved preflight counted
$0.753110328156 in prior measured charges and retained unknown allowances;
adding the $0.15 pilot cap stayed under the $2 local new-work ceiling. The
preflight snapshots are not a cross-job atomic lock; the jobs ran sequentially.

The offline analysis was generated with:

```bash
PYTHONPATH=bench:agent /workspace/prod-pager/.venv/bin/python scripts/analyze_campaign.py \
  /workspace/prod-pager-finalization/runs/m6-finalization-20261114 \
  --out runtime/m6-finalization-analysis.json
```

The [pilot archive](../evidence/m6-finalization-20261114.tar.gz) has SHA-256
`7ea8ccfd1536a83a585f19a313e6f7a3814f45b28c3031baf48c2a97b6afe988`.
It includes 63 indexed content files, controller log, offline analysis and
provenance; readback found zero hash mismatches and zero redacted members. It
passed the site secret policy and 32 MiB per-member limit; its largest member
was 330,264 bytes. See [the full pilot report](FINALIZATION_REPORT.md) for the
four rows and limitations. Two targeted faults provide no basis for a general
improvement or provider-ranking claim, and do not complete the M6 exit.


### E19. Vercel production deployment (2026-11-14)

The initial curated portfolio was deployed from clean source
`f1b7aa12374d50c4dd8a7b96737689f91ada4c2c` with Vercel CLI 65.16.0:

```bash
vercel --cwd dist/site deploy --prod --yes --project prod-pager --create-if-missing
```

The production alias is [prod-pager.vercel.app](https://prod-pager.vercel.app).
Vercel reported `READY`, target `production`, and a basic build machine with
2 cores and 8192 MB. The deployment uploaded the prebuilt static directory;
source, runtime credentials and the local lab were outside that directory.

Anonymous HTTPS returned 200. Chromium loaded all 65 HTML routes, with no
page-width overflow for documentation at 390/1440 pixels or the main page at
390/768/1440. Case selection, result controls, the saved advisory review,
actual ZIP download, extraction and serving passed. Both decks navigated from
first to last slide. The initial 26,446,818-byte ZIP matched the local build;
its SHA-256 was `11ef3aa73bb9f7a4ba2c378cc2c8a5b766c83011738da78fb76a6eaac5335cc3`.
The public PDF matched its source bytes. Raw deployment metadata, response
headers, browser results, artifact hashes and platform details are retained in
[the receipt](../evidence/vercel-deployment-20261114.json).

This is the initial hosting receipt, before the subsequent interactive
product-workspace redesign; it does not establish that later builds are
byte-identical. TLS was verified with the normal system CA trust by curl.
Chromium used trust scoped to the installed managed-environment proxy CA
public keys; there was no Vercel session or deployment-protection bypass in
these public checks. No new model calls, lab runs or performance claims are
part of this hosting verification. The earlier GitHub Pages 403 remains a
historical integration limitation, rather than a Vercel hosting blocker.


**Product workspace release.** The redesigned interface was deployed from
`b0f9926f35ec55d6b5acae86eb4f947f3d7b1973` to the same public alias. A fresh
anonymous browser run passed search and filtering, replay/pause/reset,
citation inspection, three views across all seven saved incident records,
Markdown/JSON export, keyboard navigation and layouts at 390/768/1440 pixels.
All 65 HTML routes returned 200 without browser errors. The downloaded ZIP
matched the local build and its extracted workspace worked. Four records have
report material and three have no report; these are UI fixture-availability
counts, not newly measured model-success rates. The public 10-page product
PDF matched its source bytes. Exact deployment, browser and artifact results
are in the receipt's `product_release` section. CI and the static build passed
at this source. This release adds product interaction and presentation;
historical model-study outputs and their limitations are unchanged.


### E20. Pager 0.2 desktop distribution and product acceptance (2026-11-14)

The product release adds a dedicated landing page and workspace, a platform
picker, product-only published guides, and compiled desktop launchers. The
[release receipt](../evidence/product-desktop-release-20261114.json) records the
source base and exact file hashes, compiler, host, commands and outputs.

Windows x64, macOS Apple Silicon, macOS Intel and Linux x64 packages were
cross-compiled with Go 1.27.4 and checked against their release manifest. The
Linux executable ran and extracted the exact portable workspace bytes to a
path containing spaces. That extracted HTML executed in Chromium with
networking disabled: search, replay, citation inspection, decision view and
Markdown/JSON export passed, with zero network requests or page errors.
Native source tests and extraction passed on Ubuntu, Windows and macOS in
workflow run `43663764032`. Go runtime licensing accompanies the packages.

The presentation passed 24 slide/viewport combinations (8 slides at 390,
768 and 1440 pixels) without horizontal document overflow, and print bounds
passed. Terra's screenshot audit and prioritized checklist are in
[PRODUCT_POLISH_PLAN.md](PRODUCT_POLISH_PLAN.md). The published documentation
is curated to product guides; the existing technical study records remain in
source control. These checks concern application distribution and interaction;
existing model-study outcomes are unchanged.

Public acceptance against `b4d3bdef214196d2308b2872a41e01111100bb95`
verified all five downloads against the release hashes, the interactive
landing preview, the download menu, legacy workspace navigation, all seven
records and their three views, search/filter/replay/citations, and exports.
Every rendered product page passed at 390/768/1440 pixels with zero browser
errors. JSON export includes schema version 0.2.0 and a null report for records
without an investigation report. The receipt contains the exact results.

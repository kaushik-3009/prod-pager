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

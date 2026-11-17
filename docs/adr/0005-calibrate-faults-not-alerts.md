# ADR-0005: When a fault does not page, change the fault or the system, not the alerts

Status: Accepted (2026-11-05)

## Context
The first full sweep (n=1 per fault) paged on 14 of 26 faults. An incident that
never pages never reaches the agent. The quick fix, lowering SLO thresholds or
adding one alert per fault, fits the alerting to a known answer key, and an
agent tested against it would look better than it would on a real pager.

## Decision
Alert rules stay as in ADR-0002, plus the existing cause-based alerts
(CrashLooping, QueueBacklog, EventPublishFailing, TargetDown). For each missed
page, probe per-route errors, p99 and slow ratio, then fix the actual cause:

| Cause | Faults | Fix |
|---|---|---|
| Harness bug | redis-paused (could not revert), db-lock-contention (SQL error swallowed) | fix; setup now fails loudly |
| Fault does not sustain | db-connection-hog, redis-memory-full, dns-mail-relay | sustained mechanism |
| System has too much headroom | db-missing-index, db-heavy-query, CPU throttle, fd limit | 2M orders, Postgres 0.5 CPU, harsher settings |
| Mechanism does not act here | CPU noisy neighbour | replaced with a Redis Lua neighbour |

The runner's detection timeout moved from 240 s to 360 s, because a burn just
over the slow-burn threshold took 160-240 s to page.

Example: in the 26-fault regression `db-heavy-query` sat just under the latency
threshold (slow ratio 5.57% against 6%) and did not page (E9). The fix was to
raise the fault from 10 to 14 concurrent sessions. After that it paged in 4 of 4
runs, with slow ratios of 10.7-22.9% (E10). The alert was not touched.

## Consequences
- Detection rates are measured against alert rules that were never fitted to
  the faults.
- The system is sized smaller than an idle laptop allows. Its baseline still
  passes the health gate at all three load profiles. E1-E3 predate the change
  (Postgres 1.0 CPU, 500k orders then).
- Some faults are slow burns by nature (`db-heavy-query`, about 7-12% slow), so
  their detection takes minutes.
- A fault that cannot be made to page on a host is excluded from that host's
  profile instead of being tuned.

Evidence: E7, E9, E10.

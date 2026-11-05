# ADR-0011: When a fault doesn't page, change the fault or the system, not the alerts

- Status: Accepted (2026-11-05, M2)

## Context
The first full detection sweep (sweep1, n=1 per fault) paged on 14 of 26 faults.
An incident that never pages never reaches the agent, so each miss is a hole in
the benchmark. The quickest fix is to lower SLO thresholds or add one alert per
fault. That overfits the alerting to a known answer key. An agent tested on that
alerting would look better than it would on any real pager.

## Decision
Alert rules stay as designed in M1: multi-window burn rates on 99.5%
availability and 99% < 500 ms latency (ADR-0006). The cause-based alerts already
there (CrashLooping, QueueBacklog, EventPublishFailing, TargetDown) remain. When
a fault doesn't page, I find out why with a live probe of per-route errors, p99
and slow ratio, and fix the actual cause:

| Cause | Faults | Fix |
|---|---|---|
| Harness bug | redis-paused (unrevertable), db-lock-contention (SQL error swallowed) | fix; fault setup now fails loudly |
| Fault doesn't sustain | db-connection-hog, redis-memory-full, dns-mail-relay | sustained mechanism (keeps retrying / reconnects forced) |
| System has too much headroom | db-missing-index, db-heavy-query, cpu throttle, fd limit | 2M orders, Postgres 0.5 CPU, harsher but realistic settings |
| Mechanism doesn't act on this system | CPU noisy neighbour | replaced with a Redis Lua neighbour |

One timing change: the runner's detection timeout went from 240 s to 360 s. A
burn just over the slow-burn threshold took about 160–240 s to page. Cutting it
off earlier would have measured the timeout, not the alerting.

## Consequences
- The detection rate measures fixed alerting against realistic faults. It is not
  a fitted number.
- The system is now configured somewhat smaller than an idle laptop allows. Its
  baseline still passes the health gate at all three load profiles, and M1
  evidence E1–E3 predate the change (Postgres was 1.0 CPU with 500k orders then).
- Some faults are slow burns by nature (db-heavy-query, about 7–12% slow).
  Their detection latency is minutes, and the scorecard reports it.

## Interview defence
"I treated missed pages as information. Two were bugs in my own fault harness:
one fault had never actually run, because an exception was swallowed. Others
didn't sustain, or the system had too much headroom for them to matter. I fixed
the faults and the system's sizing and left the SLO alerts alone, because
tuning alerts to a known answer key is the benchmark version of training on the
test set."

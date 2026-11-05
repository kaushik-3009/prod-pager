# ADR-0009: Reset between incidents by recreating app containers and wiping SUT metrics

- Status: Accepted (2026-11-05, M2)

## Context
Incidents must be independent (DESIGN I4). Otherwise residue from incident *k*,
such as a leaked pool, a slow-burn alert still firing, or a recent rollback in the
ledger, contaminates incident *k+1* and the scores. Two options:

| Option | Time | Memory churn | Independence |
|---|---|---|---|
| `compose down -v && up` per incident | ~90 s (500k-row seed) | high | perfect |
| Targeted reset (below) | ~5 s | low | good, with known gaps |

## Decision
A targeted reset:
1. Remove chaos residue: terminate chaos DB sessions, unpause Redis, reconnect
   networks, reissue a valid cert, recreate the index, remove chaos containers.
2. Restore data: delete orders above the seed id, truncate payments, restore
   stock, `FLUSHALL` Redis, delete ledger and flag events newer than one day.
3. `compose up --force-recreate` all app services and both providers from
   baseline config.
4. Delete SUT series and `ALERTS` from Prometheus (admin API), restart
   Alertmanager and clear the webhook sink.
5. Then run 20 s of warm-up and a 30 s health gate before injecting.

## Consequences (known gaps, stated as limitations)
- **Short history.** The agent sees about 1–2.5 minutes of pre-incident metrics,
  not hours. Comparisons like "is this normal for Tuesday?" aren't possible.
- **Slow-burn alerts behave like fast ones.** With history wiped, the 30-minute
  window only contains a few minutes of data, so the slow-burn alert often fires
  first. Detection latency is therefore a lower bound compared with a stack that
  has long history.
- **Logs and traces are not wiped.** Loki and Tempo keep earlier incidents' data.
  M3 agent tools take a `not_before` bound set at incident start, so earlier
  incidents can't leak in. That's still a design commitment to verify.
- Postgres buffer cache and the Redis process are not restarted. That is
  deliberate, since restarting them would add cold-start effects.

## Interview defence
"Full teardown per incident costs about 90 s and lots of memory churn on an
8 GB machine. A targeted reset is about 5 s plus a health gate. I enumerated
everything a fault can leave behind, reset each item explicitly, and gated
injection on a measured healthy baseline. Incidents that fail the gate are
excluded and counted, not silently scored."

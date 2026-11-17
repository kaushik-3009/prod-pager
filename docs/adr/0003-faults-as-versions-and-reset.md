# ADR-0003: Faults as versioned changes; ground-truth hygiene; per-incident reset

Status: Accepted (2026-11-05)

## Context
A bad-deploy fault should look like a real one: a version bump and an ordinary
commit message, with the defect visible only in errors, latency, logs and traces.
An environment variable such as `BUG_PRICING=1` would leak the answer to any
agent that reads container config. Incidents must also be independent, or
residue from incident k contaminates incident k+1. Recreating the whole stack
per incident costs about 90 s and heavy memory churn on 8 GB.

## Decision
1. Defects live in code, keyed by `(service, version)` in `sut/internal/release`.
   A bad deploy changes only `SERVICE_VERSION`; the ledger shows, for example,
   `v1.0.0 -> v1.4.0, "Refactor bulk discount calculation (#412)"`.
2. Config regressions (timeouts, retries, provider URL, rate limits) are real
   config changes and appear in the ledger's `config` column.
3. Ground truth goes to `runs/.../ground_truth.json`, which no agent tool can
   read. Chaos actors use realistic names (`ops-reconcile-job`,
   `bi-dashboard-refresh`) that are evidence to find, not labels.
4. Benign versions (`v1.1.0` silent, `v1.0.1` warns on every request) serve as
   red herrings, so "a version changed" is never proof.
5. Reset between incidents, about 5 s plus a health gate:
   - remove chaos residue (DB sessions, paused Redis, networks, certificate,
     index, chaos containers);
   - restore data (orders above the seed id, payments, stock, `FLUSHALL`,
     recent ledger and flag events);
   - force-recreate all app services and providers from baseline config;
   - delete SUT series and `ALERTS` from Prometheus, restart Alertmanager, clear
     the webhook sink;
   - 20 s warm-up and a 30 s health gate before injecting.

## Consequences
- Rollback is a real remediation: it recreates the container at the previous
  version.
- An agent that could read the source could map versions to defects. The agent
  has no source-code tool; this is a threat-model limit, not a guarantee.
- The agent sees only 1-2.5 minutes of pre-incident metrics. With history wiped,
  the slow-burn alert often fires first, so detection latency is a lower bound.
- Loki and Tempo are not wiped. Agent tools take a `not_before` bound set at
  incident start so earlier incidents cannot leak in.
- Postgres buffer cache and the Redis process are not restarted, to avoid
  cold-start effects.
- Incidents that fail the health gate are excluded and counted, not scored.

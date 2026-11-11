# ADR-0016: Guarded paired campaigns and a separate local operator boundary

- Status: Accepted (2026-11-11)

## Context

M4 compares several investigation conditions against the same injected
incident. A campaign must preserve the physical fault, record each condition's
result (including failures), and keep scoring truth unavailable to the agent.
Live requests also need recoverable accounting, a shared deadline, and a
campaign-level reservation. These evaluation controls must not become an agent
write path.

M5 separately needs an operator-reviewable rollback proposal. A report can be
wrong, incomplete or budget-exhausted, and a deployment can change after the
report was created. The action must remain bound to its source evidence and the
exact lab deployment state when the operator reviews it.

## Current evaluation profile

The original [DESIGN §9](../DESIGN.md) scale target was 25+ fault types × 4
seeds, or at least 100 scored incidents per configuration. The current
predeclared portable profile is deliberately different: 20 faults × 5
repetitions = 100 physical incidents. Six paired conditions over those
incidents produce 600 planned condition records. Six records from one injected
physical incident are paired observations, not 600 independent faults. Do not
describe the current profile as the original 25+ × 4 scope.

The portable profile excludes these six catalogue faults for the recorded
reasons in `bench/pagerbench/campaign.py`:

| Fault | Exclusion reason |
|---|---|
| `notifications-memory-leak` | Host memory and OOM behavior varies. |
| `inventory-cpu-throttled` | Requires calibrated cgroup CPU limits. |
| `noisy-neighbor-redis` | Host scheduling and CPU calibration vary. |
| `db-missing-index` | Known not to page on this host. |
| `db-heavy-query` | Host CPU calibration and database headroom vary. |
| `redis-paused` | Requires host container pause capability. |

These are explicit benchmark-scope exclusions, not claims that the faults are
impossible or invalid on every host. The original six-observer scale cohort was
stopped after upstream 429 failures; its outcomes remain in E13a. Amendment A
in the [prospective protocol](../M4_PROTOCOL.md) starts a separately labeled
100-attempt cohort with two concurrent read-only observers on one physical
fault. That amended cohort is active; its final results remain pending.

## Decisions

1. A physical incident is injected once for its paired conditions. Conditions
   are serial by default and their order is rotated. Optional observer
   concurrency may inspect that same physical incident in waves; it does not
   authorize concurrent fault injection. The completed two-observer TLS pilot
   is retained in E13, including its invalid reports and deadline. The amended
   scale cohort uses this process path; the pilot does not establish identical
   observation timing, provider reliability or diagnostic quality.
2. Persist each condition independently, including invalid reports, deadline
   exhaustion, provider failure, cancellation and not-started states. Never
   replace a failed attempt with an automatic rerun. Keep campaign outcomes,
   per-condition request records and offline scorecards as separate artifacts.
3. Reserve request cost before calling a provider. An unknown attempt retains
   its reservation; provider 429 circuits are tracked independently. The
   request and total cost bounds rely on advertised prices and a bounded local
   request envelope. They are protective local assumptions, not a guarantee of
   the provider's invoice.
4. A campaign owns its investigation workers and whole-run deadlines. On
   cancellation or deadline, stop owned workers, persist completed outcomes,
   and record remaining conditions as unstarted or timed out rather than
   silently dropping them.
5. The investigator has no write tools and never receives ground truth. The
   scorer reads the saved truth only after investigation artifacts have been
   recorded.
6. `pagerops` is a separate local operator process. It accepts only a validated
   rollback report with existing transcript citations, verifies that it matches
   an accepted transcript submission and the run's final status/usage, records source hashes,
   and binds the proposal to the current and previous deployment IDs, version
   and config. Execution rechecks the local Docker/Compose target and deployment
   ledger under the shared control lock.
7. The local operator journal uses a private user-owned directory, a separate
   HMAC key, an expiring one-time decision, and a recorded OS identity. Dry-run
   is the default; performing a lab write requires explicit `--execute` after
   approval. An ambiguous write remains uncertain until an operator verifies
   actual lab state and reconciles it.

## Consequences

- A paired campaign can be re-scored without reinjecting the fault, while
  crashes and incomplete work remain visible in the denominator and artifacts.
- A serial pilot gives paired observations, not independent repetitions. Model
  or tool-condition comparisons remain exploratory until a sufficiently large
  predeclared physical-incident benchmark is complete.
- The local operator boundary reduces accidental or stale rollback risk, but
  it trusts one OS user and local files. It is not multi-user authorization,
  production authentication, or a remotely exposed control plane.
- A successful proposal and approval are not evidence of recovery. The complete
  fault → investigation → explicit approval → rollback → measured recovery
  sequence remains a separate M5 acceptance item.

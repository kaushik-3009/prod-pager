# ADR-0008: Code regressions ship as service versions; ground truth stays out of the agent's view

- Status: Accepted (2026-11-05, M2)

## Context
A bad-deploy fault has to look like a real bad deploy. The deploy ledger should
show a version bump and an ordinary commit message, and the defect should show up
only in behaviour: errors, latency, logs, traces. The simple approach is an env
var like `BUG_PRICING=1`. That leaks the answer to any agent that reads the
container config or the deploy's config diff, and it would quietly inflate
accuracy.

Building one image per "commit" is the realistic option, but it costs disk and
build time on a 20 GB-free laptop (ADR-0002).

## Decision
1. Defects live in the code, keyed by `(service, version)` (`sut/internal/release`).
   A bad deploy changes only `SERVICE_VERSION`. The ledger records
   `v1.0.0 → v1.4.0, "Refactor bulk discount calculation (#412)"`.
2. **Config** regressions (timeouts, retry counts, provider URL, rate limits) are
   real config changes and are visible in the ledger's `config` column, just as
   they would be in a real deploy diff.
3. The ground truth is written to `runs/…/ground_truth.json`, which no agent tool
   can read (DESIGN invariant I3). Chaos actors use realistic names:
   `ops-reconcile-job`, `legacy-metrics-exporter`, `bi-dashboard-refresh`,
   `log-compactor`. Those names are evidence to find, not labels that give the
   answer away.
4. Benign versions exist (`v1.1.0` is silent, `v1.0.1` logs a warning on every
   request) and are used as red herrings. So "a version changed" is never proof
   on its own.

## Consequences
- Rollback is a real remediation: it recreates the container at the previous
  version, and the problem goes away.
- An agent reading the source code could map versions to defects. The agent will
  not get a source-code tool. That's documented as a limitation of the threat
  model, not a guarantee.
- The defect table is reviewable in one file, which makes the benchmark easy to audit.

## Interview defence
"I treated ground-truth leakage like test-set contamination. A version bump plus
a plausible commit message is exactly what an on-call engineer sees. The
defect has to be inferred from behaviour. And because benign deploys happen at
the same time, the shortcut of rolling back the latest deploy gets measured as
harmful."

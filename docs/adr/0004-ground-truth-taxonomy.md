# ADR-0004: Ground truth as (service, closed mechanism, action sets)

Status: Accepted (2026-11-05)

## Context
Scoring free-text root causes needs an LLM judge, which adds a second model's
errors to the headline metric. Exact match alone is too strict when ownership is
ambiguous: is a missing index on `orders` an orders problem or a Postgres one?

## Decision
- **Mechanism** is a closed enum of 24 values, scored by exact match.
- **Service** is scored by exact match on `service`. `alt_services` lists other
  defensible answers and is used for 5 of 26 faults. The scorecard reports strict
  accuracy (primary only) and lenient accuracy (primary or alternate) separately.
- **Remediation** is a set-membership check on `(action_type, target)`. A fault
  can have several correct fixes, such as rotating a certificate or failing over
  to the fallback provider.
- **Harmful actions** are listed per fault, plus global rules: restarting a
  stateful store that is not the root cause, or rolling back a service whose
  latest deploy is not the cause. If a harmful action restarts the root-cause
  service itself, the ground truth must say why; a unit test enforces this.
- Ground truth is fixed in code before any agent run, and changes go through git.

## Consequences
- Headline metrics are deterministic and re-scorable without API calls.
- The taxonomy shapes the answer space: a far-off answer and a near miss in the
  same wrong bucket score the same. The scorer keeps the agent's free text for
  failure analysis.
- The unit test already caught one inconsistency: the lock-contention fault
  listed "restart inventory" as harmful while inventory was its root cause.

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
  stateful store that is not the root cause, or rolling back a service other
  than the root cause. An action on the acceptable list is never harmful. If a harmful action restarts the root-cause
  service itself, the ground truth must say why; a unit test enforces this.
- Ground truth is fixed in code before any agent run, and changes go through git.

## Consequences
- Headline metrics are deterministic and re-scorable without API calls.
- The taxonomy shapes the answer space: a far-off answer and a near miss in the
  same wrong bucket score the same. The scorer keeps the agent's free text for
  failure analysis.
- The unit test caught one inconsistency: the lock-contention fault listed
  "restart inventory" as harmful while inventory was its root cause.
- The global rollback rule first ignored the acceptable list and flagged the
  correct rollback of every config fault as harmful. E14 was rescored after
  the fix (63 harmful fixes became 7).

# ADR-0010: Ground truth as (service, closed-set mechanism, action sets), with explicit tolerance

- Status: Accepted (2026-11-05, M2)

## Context
Scoring free-text root causes needs an LLM judge, and that adds a second model's
errors and bias into the headline metric. But exact match alone is too strict
when real ownership is ambiguous. Is a missing index on `orders` an orders
problem or a Postgres problem?

## Decision
- **Mechanism** is a closed enum of 24 values. The agent must pick one, so
  scoring is exact match.
- **Service** is exact match against `service`. `alt_services` lists other
  answers a reasonable engineer could defend, and is used sparingly (5 of 26
  faults). The scorecard reports strict accuracy (primary only) and lenient
  accuracy (primary or alternates) separately.
- **Remediation** is a set membership check on `(action_type, target)`. Faults
  can have more than one correct fix, for example rotating the cert *or* failing
  over to the fallback provider.
- **Harmful actions** are listed per fault, plus global rules: restarting a
  stateful store that isn't the root cause, or rolling back a service whose
  latest deploy isn't the cause. When a harmful action is a restart of the
  root-cause service itself, the ground truth must say why (enforced by a unit test).
- The ground truth is fixed in code before any agent run. Changes go through git,
  so a result can always be traced to the ground truth it was scored against.

## Consequences
- Headline metrics are deterministic and re-scorable without API calls.
- A taxonomy shapes the answer space. A very wrong answer and a nearly right one
  score the same. The scorer still records the agent's free text for failure
  analysis (M4/M6).
- A unit test caught a real inconsistency while the catalogue was being written:
  the lock-contention fault listed "restart inventory" as harmful while
  inventory was its root-cause service.

# ADR-0012: A proposed fix must act on the report's own root cause

Status: Accepted (2026-11-18)

## Context
Harmful proposals in the benchmark are mostly rollbacks of a decoy: an
unrelated deploy or config change that landed near the fault (6 of 7 in E14,
and both in the Phase 1 re-run). Two kinds exist:

1. The diagnosis blames the decoy and the fix rolls it back. The report is
   wrong but consistent.
2. The diagnosis names the real cause and the fix rolls back something else.
   The report contradicts itself (E22 `provider-slow`, no runbooks: root cause
   `provider`, fix `rollback(notifications)`).

## Decision
At submission, reject a report whose fix contradicts its own diagnosis:
a rollback must target `root_cause.service`, and a restart or scale of a shared
datastore (Postgres, Redis) must have that datastore as the root cause. The
rejection tells the model to propose the fix for its root cause instead. It is
the same policy the scorer uses to call an action harmful, applied to the
report's own fields; it never sees ground truth.

## Consequences
- Coverage is small and stated as such: applied to past reports it would have
  rejected 1 of 271 in E14 and 1 of 58 in Phase 1, that is 2 of the 9 harmful
  proposals. Kind 1 above, the common case, needs better decoy reasoning, not
  validation, and is still open.
- In the tool loop a rejected report gets a repair turn. The single prompt has
  none, so a contradictory single-prompt report now ends with no report
  instead of a harmful one.
- Restarting an application service is not covered; restarts of the root-cause
  service are sometimes the right fix.

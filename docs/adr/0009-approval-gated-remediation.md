# ADR-0009: Approval-gated remediation is a separate tool

Status: Accepted (2026-11-11)

## Context
The investigator is read-only. Operators still need a rollback proposal they can
review. A report can be wrong, incomplete or budget-exhausted, and the deployment
can change after the report is written, so an action must stay bound to its
evidence and to the exact deployment state it was reviewed against.

## Decision
`pagerops` is a separate local operator process; the investigator has no write
tools and never receives ground truth.
1. It accepts only a validated rollback report whose cited evidence exists in
   the transcript and which matches the transcript's accepted submission and the
   run's final status and usage. It records source hashes.
2. It binds the proposal to the current and previous deployment ids, version and
   config. Execution rechecks the Docker/Compose target and deployment ledger
   under the shared control lock.
3. The journal lives in a private user-owned directory with its own HMAC key. A
   decision is one-time and expires, and the approver's OS identity is recorded.
4. Dry-run is the default. A lab write needs approval and an explicit
   `--execute`. An ambiguous write stays "uncertain" until an operator checks the
   actual lab state and reconciles it.

## Consequences
- This reduces accidental or stale rollbacks. It trusts one OS user and local
  files; it is not multi-user authorisation or a remote control plane.
- A budget-exhausted report can be reviewed only with an explicit
  acknowledgement.
- An approved proposal is not evidence of recovery. Recovery is measured
  separately (E17).

Evidence: E17.

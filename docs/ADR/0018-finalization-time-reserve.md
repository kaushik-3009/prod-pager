# ADR-0018: Test an opt-in finalization time reserve

Date: 2026-11-14. Status: experimental; disabled by default.

## Context

The first three MiMo reference replays produced six iterative investigations
that reached their hard deadline without attempting a report. Their final
requests were still in flight. This motivates testing a policy that stops
starting new investigative turns earlier; it does not establish that tools
were slow or that a longer deadline would improve diagnosis.

## Decision

Add `reserve_final_seconds` to the investigation budget, defaulting to zero.
At a model-call boundary, once the configured reserve remains, use the existing
forced-report path. Do not interrupt or retry an in-flight request, extend the
deadline, increase call or context limits, or bypass cost reservations. The
single-prompt baseline has no iterative reserve behavior.

Measure zero versus 60 seconds on two explicitly targeted new replays after
the 20-fault reference study. Keep that study's frozen code and results intact.
The [prospective pilot protocol](../FINALIZATION_PROTOCOL.md) fixes conditions,
selection, spending preflight and outcome reporting before the pilot starts.

## Consequences

The policy may trade investigation depth for report coverage. A slow request
can consume the reserve, and a forced report can still be wrong or invalid.
Forced reports retain `budget_exhausted` status and do not gain strict success
credit. Report coverage, diagnostic fields, latency and unknown costs must be
reported separately; two targeted faults cannot establish general improvement.

The additional budget field changes saved identity metadata even at zero.
Historical checkpoint/campaign resumes can reject configuration drift. Preserve
those artifacts, use their pinned source for reproduction, and start new
experiments in fresh output directories rather than rewriting old metadata.

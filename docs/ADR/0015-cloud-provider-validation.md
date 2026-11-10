# ADR-0015: Preserve cloud validation failures and pin investigation providers

Date: 2026-11-10. Status: accepted for the M3 validation run.

## Context

The cloud machine differs from the original laptop. Its Docker daemon cannot
enforce the configured cgroup resource limits. The documented missing-index case
did not cause an SLO page within the full detection window. Model availability
also differs by provider: the first Relace smoke was rate-limited, while its
retry and the Morph and Darkbloom smoke calls succeeded.

## Decision

Retain the original incident outcomes, including an undetected fault and budget
exhaustion. Add the existing provider certificate-expiry fault as an explicitly
labeled contingency; do not change alert thresholds or recalibrate a fault to
make this environment page. Do not repeat the established database detection
miss for the second provider.

Pin Morph and Darkbloom separately. Reuse the recorded flag and queue incident
specifications, and use the same appended certificate specification for both.
Keep prompts, tools, budgets, fault definitions, load profiles and noise plans
unchanged. Record source commits and setup differences; these small samples do
not establish a general provider ranking.

Keep the existing bounded HTTP retry policy (three attempts, 180-second request
timeout, exponential backoff starting at two seconds). There are no automatic
incident reruns. A budget-exhausted report remains a budget-exhausted outcome.
Audit provider identity, citations, measured response cost and planned-but-unrun
incidents. Stop after repeated infrastructure errors and preserve every attempt.

## Consequences

The cloud run can validate the investigation path without asserting that all
resource-sensitive faults reproduce laptop results. Transcripts retain enough
information for offline replay and review. Cost is provider-reported cost for
recorded successful responses; failed HTTP attempts can leave billing uncertain.

The current call policy permits a forced final response after the investigative
budget is reached. It is not a hard total-call or dollar cap. Strict total-call
and dollar enforcement remain outstanding budget work; this run must not claim
the full I7 guarantee from the design.

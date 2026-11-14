# ADR-0017: Keep the decision model beside the investigator

Date: 2026-11-14. Status: accepted for the local research workflow.

## Context

Pager's investigation agent chooses read-only tools, gathers evidence and writes
a cited report. Its deterministic benchmark scorer compares that report with
fault truth afterward. An additional model can review the relationship between
a report and its evidence, but should not see truth or become an implicit
approval authority. Adding that model inside the measured investigation loop
would also change the existing comparison condition.

## Decision

Use Liquid D1.1 through OpenRouter's typed decisions interface as an optional
post-report shadow check. Supply the report and bounded excerpts of the evidence
it cites; validate reference IDs locally. Request the closed choice `supported`
or `needs_more_investigation`. Preserve the submitted payload, actual model and
provider, response, probabilities, evidence truncation, source hashes and cost
journal in a separate directory.

Keep agentic investigation as the primary workflow. The decision check cannot
rewrite the investigation, trigger more tools, change benchmark scoring, approve
an action or execute remediation. Default review commands prepare a request
offline; live requests are explicit. Batch reviews retain missing reports and
failed requests, and share a cumulative allocation including compatibility runs.

## Consequences

This keeps historical comparisons interpretable and makes the extra model's
input and output inspectable. A supported judgment can still accompany a wrong
diagnosis: bounded evidence may omit contrary signals, and the decision model
does not have fault truth. Its response probabilities and concentration are not
measured calibration. Evaluate these judgments against offline scores without
tuning thresholds on the same sample. The separate operator boundary continues
to require evidence and current deployment state before any local action.

The live compatibility record, including two adapter-validation failures, is
retained in [E15](../EVIDENCE.md#e15-liquid-decision-check-and-mimo-tool-compatibility-2026-11-14).
The matched reference cohort is specified in [MIMO20_PROTOCOL.md](../MIMO20_PROTOCOL.md).

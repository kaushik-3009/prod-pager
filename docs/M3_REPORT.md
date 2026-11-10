# Pager M3: read-only incident investigation with GLM-5.3-flash

This report covers completed Morph and Darkbloom cloud runs. The source for
the finalized evidence entry is [E11 in the evidence log](EVIDENCE.md#e11). A
portable run archive is planned at
[`evidence/m3-cloud-20261110.tar.gz`](../evidence/m3-cloud-20261110.tar.gz).

## Results report

### System and method

Pager pairs an observable microservice lab with a LangGraph investigator. On a
critical alert, the agent can inspect Prometheus metrics, Loki logs, Tempo
traces, deploy and feature-flag history, container state, dependency health and
generic runbooks. It returns a structured report with evidence references.
Tools are read-only, and benchmark ground truth is outside the agent's reach.

The initial Morph run used GLM-5.3-flash through OpenRouter on three
preselected mechanisms: a feature flag, poison queue message and missing
database index. It used seed 41, one repetition, a 360-second alert-detection
timeout, default prompt/tools/runbooks and default investigation budgets. The
missing-index case did not page. A provider-certificate-expiry incident was
then appended as a labeled contingency; the database case was not repeated for
another provider. This follows [ADR-0015](ADR/0015-cloud-provider-validation.md):
preserve the miss and do not change alert thresholds or fault severity.

### Per-incident outcomes

| Provider and incident | SUT outcome | Agent result | Diagnosis / failure | Replay | Responses / terminal attempts | Parsed-response cost¹ | Agent wall time |
|---|---|---|---|---|---:|---:|---:|
| Morph · `flag-new-pricing` | Detected, 63.1 s | Valid, cited; `budget_exhausted` | Correct: `orders / feature_flag` | Passed | 31 | $0.00602007120 | 43.3 s |
| Morph · `queue-poison-message` | Detected, 38.1 s | Valid, cited; `budget_exhausted` | Wrong mechanism: `worker / consumer_stalled`; truth is `poison_message` | Passed | 31 | $0.00974128518 | 122.1 s |
| Morph · `db-missing-index` | Valid incident; undetected at 360 s | No investigation | Detection miss; no agent diagnosis | N/A | 0 | N/A | N/A |
| Morph · `provider-cert-expired` (contingency) | Detected, 31.2 s | Valid, cited; `complete` | Correct: `provider / cert_expired` | Passed | 13 | $0.00417442608 | 124.6 s |
| Darkbloom · `flag-new-pricing` (original) | Detected, 67.1 s | Crashed; no report | Malformed JSON in HTTP 200 response caused `JSONDecodeError` | N/A | 1 malformed response | $0.0002018214 | N/A |
| Darkbloom · `queue-poison-message` | Detected, 38.1 s | Crashed; no report | Three responses, then terminal HTTP 429 after three request attempts | N/A | 3 responses + 3 failed attempts | $0.00025983837 | N/A |
| Darkbloom · `provider-cert-expired` | Detected, 31.1 s | Crashed; no report | Eight responses, then terminal HTTP 429 after three request attempts | N/A | 8 responses + 3 failed attempts | $0.00029727918 | N/A |
| Darkbloom · `flag-new-pricing` (one retry after parser fix) | Detected, 59.1 s | Crashed; no report | HTTP 429 after three request attempts; no parsed response cost available | N/A | 0 responses + 3 failed attempts | Unknown | N/A |

Strict service/mechanism matches describe report fields, not an M4 score.
Design I7 treats a budget-exhausted incident as incorrect even when those fields match.

¹ Cost is the sum of OpenRouter `usage.cost_usd` values parsed from successful
responses, as recorded by the audit. It is not a confirmed invoice total.
Billing remains uncertain for legacy retries and failed requests; this applies
especially to the Darkbloom crashes. Do not add these values into a total that
implies complete billing.

The Morph flag and queue runs returned structurally valid, cited reports but
made 31 model calls despite a 30-call investigation budget: the current graph
forces a final response after the limit. The queue report's explanation was
plausible but named the wrong fault mechanism. The TLS contingency report
correctly traced payment failures to an expired provider certificate rather
than a nearby unrelated orders deploy. All three Morph reports were replayed
offline and matched their saved reports. The missing-index incident is a
detection miss, not an agent outcome.

Across the eight benchmark attempts (Morph's original three plus TLS
contingency; Darkbloom's original three plus one flag retry), three Morph
reports were valid, cited and replayed. Two matched strict service-and-
mechanism ground truth; one named the wrong mechanism. Two reports ended in
`budget_exhausted`, and one completed. Darkbloom produced four crashes and no
reports. The missing-index incident was the one valid but undetected attempt.
The earlier no-traffic k6 preflight was a separate invalid harness attempt,
outside these eight.

The first Darkbloom flag response was malformed JSON despite HTTP 200; bounded
protocol handling was fixed before the one planned retry. That retry, like the
queue and TLS runs, exhausted three attempts on HTTP 429. No further retries
are planned.

### Preserved setup outcomes and controls

An earlier flag preflight was invalid because k6 produced no gateway traffic;
it is retained separately from the valid Morph and Darkbloom runs. The cloud
Docker runtime reported no cgroup enforcement, so memory-sensitive fault
behavior cannot be certified from this environment.

The Morph run manifest records clean commit
`bd38808d22daeb0f540221cb3de808d6196f051a`. The appended Morph TLS run records
`af2abbe554a3f757286be892c13af06595738e81` with a dirty tree. The Darkbloom
run used the same fault specifications and experiment controls. Differences
between source revisions were accounting, cloud setup and client robustness;
prompt, tools, budgets, fault definitions, load profiles and noise plans were
unchanged. These small samples do not support a statistical model comparison
or provider ranking.

The configured 30-call limit is not a hard total-call limit because the graph
adds a forced final call; there is no hard dollar cap. ADR-0015 records this as
outstanding budget work, so these results do not establish the full DESIGN I7
budget guarantee. Temperature is not pinned. No general accuracy rate is
claimed.

Final verification passed: `make test-unit` reported 87 Python tests plus the
Go and Prometheus rule checks; the agent suite reported 80 passing tests. Lint
and typecheck also passed. These are implementation checks, not model-quality
measurements.

## Blog narrative

### Making an incident agent show its work

Pager starts from a practical on-call problem: when a page arrives, an engineer
has to connect alerts with metrics, logs, traces and recent operational changes
before choosing a response. The project puts that investigation into a lab
where faults have known causes, while keeping those causes hidden from the
agent.

Morph's first incident reports show both the useful path and its limits. On a
feature-flag failure, the investigator tied failing order requests to the new
pricing path and proposed disabling the flag. On a poison-message incident, it
noticed the worker crash loop but called the mechanism `consumer_stalled`
instead of `poison_message`. Both reports cited observed evidence, but both
reached the forced-final-call state after the investigation limit. A separate
certificate-expiry case produced a complete report that traced the payment
failures to the provider's expired TLS certificate, not a nearby orders deploy.

The missing-index case did not page in the cloud runtime, so it remains a
detection miss rather than an agent result. Darkbloom's four runs crashed: one
malformed HTTP 200 response and three rate-limited runs, including the single
flag retry after the parser fix. The results show why a small live-model check
must retain failures and tool transcripts:
the investigation path can produce checkable reports, yet budget handling,
provider reliability and some diagnoses still need work. This is a systems
report, not a model contest.

## Evidence-backed résumé bullets

- Built a read-only incident investigator that connects alerts with metrics,
  logs, traces and operational history, then validates report citations against
  evidence captured during the run.
- Morph produced three valid, cited and replayed incident reports: one correct
  diagnosis with budget exhaustion, one wrong fault mechanism with budget
  exhaustion, and one complete correct contingency diagnosis.
- Preserved an undetected database-index incident, an invalid no-traffic
  preflight and four Darkbloom provider/protocol crashes; recorded
  parsed-response costs while disclosing uncertain billing for retries and
  failed requests.

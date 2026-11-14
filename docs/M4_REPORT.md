# M4 interim report — partial, funding-stopped

**Status: incomplete.** The amended two-observer campaign stopped on
2026-11-11 after provider requests returned HTTP 402 and the operator cancelled
the run. The saved scorecard says `abort_reason: cancelled`. It is a snapshot
of a planned 100-physical-attempt evaluation, not the M4 100-attempt exit or a
model ranking. No condition or physical failure was silently replaced. If the
campaign is resumed, existing physical-attempt directories are skipped, including
the cancelled pre-injection attempt; any later report must identify the restart
and retain this snapshot.

The cohort had **77 injected physical attempts**: 74 detected and three
undetected. The three undetected attempts were `db-connection-hog`. A further
attempt, index 077 (`gateway-retry-storm`), was cancelled before injection and
is recorded as `error` with `injected_at: null`; 22 planned attempts have no
physical result. These categories sum to 100 planned attempts. Six conditions
observed each detected fault, yielding 444 observed condition invocations;
those are paired observations on 74 physical faults, not 444 independent faults.

The first six-observer cohort stopped after one detected incident and three
Morph HTTP 429 failures; a second attempt was cancelled before injection. It is
a separate retained cohort. Amendment A prospectively changed the new cohort to
two concurrent observers; the provider reported upstream rate limiting, but its
cause was not established. The initial cohort is not pooled into the tables
below. See [M4 protocol and Amendment A](M4_PROTOCOL.md) and the retained
[funding-stop snapshot](../evidence/m4-funding-stop-20261111.tar.gz) for raw artifacts.

## Configuration and scope

The manifest records clean source commit
`49debac6be322608c1f9900305ac857c4f2268bd`, Linux x86_64 with kernel
6.18.57 and glibc 2.41. The CPU model was not recorded in the manifest. The
prospective plan used 20 portable fault IDs, five seeded repetitions each,
campaign seed `20261111`, a 360-second detection window, 20-second post-agent
hold, and two concurrent observers on each single live fault. Each detected
incident had two models (GLM-5.3-flash/Morph and Claude Haiku 5.5/Anthropic via
OpenRouter), each under tool-agent, fixed single-prompt and no-runbooks
conditions. Each condition had a 30-call total, 120-second investigation
deadline, 4096 output-token maximum and 64 KiB request envelope. The parent
watchdog allowed 30 seconds of startup/teardown grace. The campaign's local
request reservations and provider circuits are conditional controls, not an
assurance of the provider invoice. The six excluded fault types and the reasons
for excluding them were declared before the run in the protocol.

Later operator, documentation, packaging and offline-analysis changes were
committed during the run. The checkpoint checkout is `abf5859`; its investigator,
benchmark, SUT, alert, load and runbook paths are identical to the launch source.
The controller stop receipt records the checked paths and checkpoint hardware.
The whole later checkout is not the original clean launch commit.

## Observed outcomes

Each row below has 100 planned records: 74 detected and invoked, three
undetected, one cancelled before injection, and 22 unrun. `Complete`, `budget`,
`deadline`, `failed`, and `crashed` are terminal agent statuses among the 74
observed invocations. The report columns are counts among those invocations;
valid reports can be produced during budget exhaustion, but strict RCA and
remediation correctness require status `complete` as well as valid schema and
citations.

| Condition | Complete | Budget | Deadline | Failed | Crashed | Valid report | Strict RCA | Lenient RCA | Service | Remediation | Harmful action |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Claude no runbooks | 68 | 2 | 1 | 1 | 2 | 68/74 | 44/74 | 44/74 | 61/74 | 39/74 | 12/68 |
| Claude single prompt | 0 | 0 | 0 | 73 | 1 | 0/74 | 0/74 | 0/74 | 0/74 | 0/74 | 0/0 |
| Claude tool agent | 65 | 5 | 0 | 3 | 1 | 65/74 | 42/74 | 42/74 | 59/74 | 40/74 | 14/65 |
| GLM no runbooks | 17 | 45 | 11 | 0 | 1 | 42/74 | 10/74 | 11/74 | 13/74 | 8/74 | 11/42 |
| GLM single prompt | 57 | 0 | 1 | 15 | 1 | 57/74 | 35/74 | 35/74 | 53/74 | 39/74 | 14/57 |
| GLM tool agent | 18 | 45 | 10 | 0 | 1 | 39/74 | 14/74 | 14/74 | 17/74 | 12/74 | 12/39 |

`Valid report` means a persisted report passed schema validation and all cited
IDs existed in the recorded transcript. Strict RCA requires the primary service
and mechanism to match the recorded truth; lenient RCA also accepts a declared
alternative service. `Service` checks the primary service only. `Remediation`
requires an exact acceptable action type and target, with the same completion
and validity requirements. `Harmful action` is evaluated only for valid reports
with a comparable action, including valid reports from exhausted investigations;
its denominator differs and `0/0` is unknown, not a zero harm rate. These are
scorer fields, not an independent assessment of production safety.
Detection misses, the pre-injection cancellation and unrun records are reported
separately; they do not enter the 74-invocation agent denominator.
Harmful-action counts classify proposals against benchmark truth. The read-only
investigator executed none of those proposed actions.

Across the 444 invocations, 225 completed, 97 exhausted a budget, 23 exceeded
a deadline, 92 failed and seven crashed. Two crashes carried HTTP 429, both in
case 052; five carried HTTP 402, all in case 076. These are terminal outcomes,
not a complete count of underlying request failures. No inference is made that
the provider failures were caused by concurrency or by a particular condition.

## Provisional failure observations

The following are **per-condition incident counts**, not counts of individual
errors. Categories overlap: one incident may contain repeated rejected reports,
empty queries and a later valid report. They are based on recorded events and
should not be summed into independent failures.

| Observation | Claude no runbooks | Claude single | Claude tool | GLM no runbooks | GLM single | GLM tool |
|---|---:|---:|---:|---:|---:|---:|
| At least one rejected submission for invalid citations | 67 | 71 | 69 | 4 | 10 | 3 |
| At least one rejected submission for other schema/validation error | 7 | 2 | 10 | 0 | 0 | 0 |
| Budget-exhaustion marker | 2 | 0 | 5 | 45 | 0 | 45 |
| Deadline marker | 1 | 0 | 0 | 11 | 1 | 10 |
| Request-envelope-limit marker | 2 | 0 | 5 | 17 | 0 | 22 |
| At least two empty PromQL results | 50 | 0 | 51 | 69 | 0 | 71 |
| At least two empty log searches | 46 | 0 | 51 | 23 | 0 | 30 |
| At least one recorded tool error | 5 | 2 | 2 | 17 | 2 | 22 |

A rejected submission does not necessarily mean the final report was invalid:
interactive conditions may correct a submission, whereas the single-prompt
baseline has one request and no repair call. Repeated empty telemetry means
recorded successful tool results said `no series` or `no log lines`; it does
not by itself prove an unavailable backend. The citation-submission behavior,
request-envelope pressure, and repeated unproductive evidence gathering are
controllable areas to investigate after the full planned data is available.
They are provisional candidates, not selected fixes or a completed M6 taxonomy.
The count of valid reports with a wrong primary service or mechanism is also
available in the saved offline analysis; it applies only where a valid report
exists and is not a denominator for all invocations.

A separate, bounded container-log capture during case 020 showed repeated Go
panic traces. Four recorded agent queries explicitly searched worker logs for
`panic` and returned no lines; configured OTLP forwarding covers structured
application logs. This suggests an observability gap for that incident, but the
recorded searches do not establish every Loki stream's contents. The capture is
supplemental and was never added to agent inputs.

## Cost and measurement coverage

The ledger snapshot contains 4,945 measured request entries and 30 unknown
request entries retaining their reservations. Among 444 observed invocations,
436 have scorer cost state `complete`, three `partial`, and five `unknown`.
The scorer also flags billing uncertainty for 30 invocations. `Complete` here
means parsed response-cost coverage under the scorer's transcript rules, not a
verified invoice or proof that failed requests were free. The 156 planned
condition records without an invocation are not zero-cost observations. No
account balance or invoice total is inferred.

Detection latency distributions cover 74 detected physical attempts, with
nearest-rank p50 44.1 s and p90 122.2 s. Per-condition latency, tool calls,
tokens and parsed-cost distributions and their coverage are in the saved
scorecard; missing or incomplete transcripts reduce coverage. Concurrent
observers share one live system, so their evidence can differ with time and
control-plane load. The sample uses one host, synthetic faults, repeated fault
families and snapshots of model/provider behavior; it cannot establish general
production accuracy or provider rankings. Wilson intervals in the scorecard
are conditional on its independent-incident assumption; paired model or
ablation comparisons require a paired analysis and explicit exclusions.

## Reproduction and interpretation

The launch command and scope are recorded in [the protocol](M4_PROTOCOL.md).
The snapshot analysis was produced without new model calls or fault injection:

```bash
.venv/bin/python scripts/analyze_campaign.py runs/m4-release100-p2-20261111 \
  --out runtime/m4-funding-stop-analysis.json
```

The analyzer reads the campaign/condition manifests, physics results, scorer
rows and persisted transcripts. It counts each marked category at most once per
condition incident and retains examples; the JSON is a local derived artifact,
not a new model result. The scorecard is generated by
`pagerbench.scoring.score_runs` from the six condition directories, with planned
manifest rows retained even if unrun. The raw snapshot, original source commit,
configuration, transcripts and ledger—not this interim prose—are the evidence
for re-analysis. Once funding is available, record any same-identity continuation
under the original conditions and keep this funding-stop snapshot and all failures.

# Twenty-fault investigation and shadow decision study

**Completed lab run, limited scope.** Twenty preselected physical faults were
replayed for the MiMo reference cohort. All 20 were detected and reverted with
no recorded revert error. The 60 MiMo condition outcomes were three complete,
six failed and 51 deadline-exceeded. This is not completion of the historical
100-attempt campaign, a production accuracy claim or a provider ranking.

The selection was fixed before MiMo outcomes: one of the first 77 injected
historical specifications for each portable fault family, chosen using only
planned load and noise. The selected low/medium/high loads were 7/7/6 and
zero/one/two noise counts were 6/9/5. See the
[prospective protocol](MIMO20_PROTOCOL.md). The 60 historical GLM condition
rows are reused, including failures and exhausted investigations. MiMo
replayed the same seeds, loads, noise and offsets in **new** physical incidents;
GLM and MiMo did not observe the same ongoing faults, and the time-varying
telemetry or provider conditions could differ. No new Haiku calls were made.

## Experiment and evidence

The MiMo controller ran from clean commit
`1b75219b48802d5bd0638b45d900024d0277e633` on Linux x86_64, kernel 6.18.57,
glibc 2.41, five visible CPUs and 34,906,004 KiB host memory. The exact source,
container image IDs and command are in the operator runtime receipt. The
controller used the existing cloud Compose mounts; before any certificate fault,
a recorded runtime wiring change aligned the clean worktree's certificate
path with the mounted lab certificate directory. It did not change source.

Each physical fault had three MiMo conditions in waves of two: tool agent,
single prompt and tool agent without runbooks. Each used 30 total logical
calls, a 120-second investigation deadline, 4096 output tokens, a 64 KiB
request envelope and one HTTP attempt per request. The ordered authorized
routes were Darkbloom, Xiaomi and DeepInfra; actual parsed responses identify
which provider handled them. The campaign budget was $1.50 in conditional local
reservations. Separate Liquid work had a $0.25 allocation and compatibility
checks a $0.25 buffer; these allocations are not verified invoice ceilings.

The retained [reference archive](../evidence/mimo20-reference-20261114.tar.gz)
contains the raw campaign, scorecard, source/selection/price provenance,
controller log and combined offline analyses. Its SHA-256 is
`7163f54a1ae47eaf50f3caecaca3b30c814b1cb9a62e602888f136e4c4cc92a3`.
The archive has 681 indexed content files, zero redacted members and zero
hash mismatches on readback; it passed the site's secret policy and 32 MiB
per-member limit. The largest member was 2,146,417 bytes. The separate
[decision-study archive](../evidence/decision-study-20261114.tar.gz), SHA-256
`b85dd625e2b86b29c1b02f2dad45c227246ba90e45bbc1f972a49fe02f7226a0`,
retains both shadow batches and their journals.

## Investigation outcomes

Each row has 20 planned and observed investigations. `Valid` requires a
persisted report with a valid schema and existing citation IDs. Primary service
and mechanism match are reported **only for valid reports**, so `0/0` means no
comparable reports. Strict RCA requires `complete` status, valid schema and
citations, and both primary service and mechanism matches. Remediation also
requires completion and validity plus an exact acceptable action type/target.
Budget-exhausted reports can have matching fields while receiving a strict
failure. These field and completion criteria are different from a free-text
judgment about whether a narrative is useful.

| Cohort / condition | Complete | Failed | Budget exhausted | Deadline | Valid | Primary service | Mechanism | Strict RCA | Remediation |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Historical GLM tool agent | 4 | 0 | 14 | 2 | 10/20 | 9/10 | 7/10 | 4/20 | 3/20 |
| Historical GLM single prompt | 17 | 3 | 0 | 0 | 17/20 | 15/17 | 9/17 | 9/20 | 12/20 |
| Historical GLM no runbooks | 2 | 0 | 15 | 3 | 11/20 | 10/11 | 9/11 | 1/20 | 1/20 |
| MiMo tool agent | 0 | 0 | 0 | 20 | 0/20 | 0/0 | 0/0 | 0/20 | 0/20 |
| MiMo single prompt | 3 | 6 | 0 | 11 | 3/20 | 3/3 | 1/3 | 1/20 | 3/20 |
| MiMo no runbooks | 0 | 0 | 0 | 20 | 0/20 | 0/0 | 0/0 | 0/20 | 0/20 |

The model rows are shown for transparency, not as a ranking. This is one
selected incident per fault family on one lab host, with noncontemporaneous
physical replays and different live provider conditions. All condition failures
remain in the 20-observation strict and remediation denominators. Four MiMo
no-runbooks investigations and six MiMo tool-agent investigations had at
least two empty recorded log searches; 13 and ten respectively had at least
two empty PromQL results. These categories can overlap and an empty result does
not itself prove a backend failure. The single-prompt condition had one recorded
incident with a rejected citation submission. No post-hoc repair or automatic
retry was added.

Physical detection latency, counted once per fault, had nearest-rank p50
44.1 seconds and p90 68.1 seconds (20 observations). For the two iterative
MiMo conditions, recorded time-to-finish p50 and p90 were both 120 seconds
(20 observations each), consistent with their deadline statuses. Some
single-prompt timeout states carry a zero initial-state time-to-finish; those
zeros do not establish zero-duration investigations and should not be used to
summarize latency.

## Provider and cost coverage

Across the MiMo cohort, 281 non-replayed parsed model responses recorded the
requested model: 240 identified Darkbloom and 41 Xiaomi; none identified
DeepInfra. Provider information covers parsed responses, not failed or unknown
requests. The parsed response charges sum to **$0.148494375216**. The shared
ledger retained 51 unknown request reservations totaling **$0.561**; no
reservation was still pending and no 402 circuit stop was recorded. Unknown
charges are not zero and these figures are not an invoice total.

| MiMo condition | Parsed responses | Parsed-response cost | Invocations with parsed cost | Billing-uncertain invocations |
|---|---:|---:|---:|---:|
| Tool agent | 140 | $0.075005114976 | 20/20 | 20/20 |
| Single prompt | 9 | $0.007988891328 | 9/20 | 11/20 |
| No runbooks | 132 | $0.065500368912 | 20/20 | 20/20 |

Input-token totals are 655,270 uncached plus 87,808 cache-read for tool agent,
28,212 plus 1,024 for single prompt, and 573,588 plus 56,896 for no runbooks;
output totals are 29,119, 24,388 and 25,606 respectively. These count parsed
responses only. The adapter's input field excludes cache reads. The scorecard's
`complete` parsed-cost state is not proof that a failed request was unbilled;
its separate billing-uncertainty field identifies all 51 affected invocations.

## Liquid shadow reviews

Liquid D1.1 reviewed only the selected historical GLM tool-agent reports and
their bounded cited evidence; it did not receive fault truth or authorize an
action. Ten reports existed and were reviewed, and ten missing reports were
skipped without calls. All ten typed assessments were `supported`. Nine of the
ten reports matched the primary service field, seven matched the mechanism,
and six matched both. Four passed strict RCA; two additional reports matched
both fields but had `budget_exhausted` status. Thus six strict failures do not
mean six incorrect diagnostic fields.

Of the four field mismatches, three used broader mechanism labels, while one
named `postgres` instead of primary service `inventory` for lock contention;
the latter is a scorer-accepted alternative service. Liquid evaluates support
for a bounded narrative, while strict scoring applies a different taxonomy and
completion rule. Their disagreement is not a measured false-positive rate or
calibration result. The 10 reviews reported $0.00044878 in parsed response
charges, or $0.00055846 including three earlier compatibility calls. The
separate MiMo tool-agent shadow batch had **20 missing reports and made no new
model calls**; it cannot establish Liquid performance on MiMo reports.

## Reproduce offline

The original campaign command, selection and budget controls are in the
[protocol](MIMO20_PROTOCOL.md) and archived runtime receipt. The following
commands analyzed the completed files without model calls or fault injection:

```bash
PYTHONPATH=bench:agent /workspace/prod-pager/.venv/bin/python scripts/analyze_reference.py \
  --old /workspace/prod-pager/runs/m4-release100-p2-20261111 \
  --new /workspace/prod-pager-bench20/runs/mimo20-reference-20261114 \
  --selection runtime/mimo20-selection.json \
  --decision-batch runs/liquid-glm20-20261114 \
  --out runtime/mimo20-comparison.json
PYTHONPATH=bench:agent /workspace/prod-pager/.venv/bin/python scripts/analyze_campaign.py \
  /workspace/prod-pager-bench20/runs/mimo20-reference-20261114 \
  --out runtime/mimo20-failure-analysis.json
```

The comparison checks the selected specification and source/provenance hashes;
it retains unknown, missed and failed statuses. The archive's combined analysis
is a derived snapshot, while the raw manifests, reports, transcripts and ledgers
remain the basis for rescoring. The historical funding-stopped 100-attempt
cohort remains separate in [the M4 report](M4_REPORT.md).

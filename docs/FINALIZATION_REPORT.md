# Finalization-reserve pilot — completed, two targeted faults

The 60-second finalization reserve **did not produce a completed report in this
two-fault pilot**. Both faults were detected and reverted without a recorded
revert error. All four investigations reached the 120-second deadline, and none
produced a report. The result is limited to these two deliberately selected
faults and this provider/model snapshot; it does not establish the general effect
of a finalization reserve or complete the broader M6 improvement-loop exit.

## Method

The [prospective protocol](FINALIZATION_PROTOCOL.md) selected historical
specification indices 0 (`queue-poison-message`) and 4
(`notifications-timeout-config`) after early MiMo reference deadline outcomes
were observed. This was a targeted follow-up, not a blind sample. Each was a
new physical fault injection, with its original seed, load, noise and offset.
Two tool-agent conditions observed each ongoing fault concurrently: the
baseline reserved zero seconds and the intervention reserved 60 seconds for a
final report. Both used `xiaomi/mimo-v2.6-flash`, the approved ordered
Darkbloom/Xiaomi/DeepInfra routes, runbooks, 30 total calls, 120 seconds,
4096 output tokens, a 64 KiB request envelope and one HTTP attempt per request.

The candidate source was clean commit
`262cfee54269518c7b34c953afc66e7b53dfc7cf` on Linux x86_64, kernel 6.18.57,
glibc 2.41. The CPU model was not captured in its manifest. The selected specs,
source and candidate implementation hashes, price snapshot, budget receipts,
condition controls and actual order are recorded in the archive. A preflight
accounted for the completed reference, all three M5 attempt ledgers, the MiMo
compatibility ledger and the latest Liquid batch: prior measured charges plus
retained unknown allowances were $0.753110328156, and the pilot cap was $0.15,
within the $2 local new-work ceiling. The snapshots are not an atomic global
lock; the paid jobs were scheduled sequentially. These local controls are
conditional on price assumptions and do not establish the provider invoice.

## All four observations

Both physical detections occurred at 46.1 seconds. Both physical results record
`revert_error: null`. Each condition's 120-second time-to-finish is the recorded
deadline outcome, not a successful diagnosis time. Parsed response cost excludes
an interrupted request whose billing is unknown.

| Physical fault | Reserve | Agent status | Report / valid citations | Strict RCA | Remediation | Parsed responses / request intents | Parsed response cost |
|---|---:|---|---|---:|---:|---:|---:|
| queue-poison-message | 0 s | deadline_exceeded | absent / unknown | false | false | 6 / 7 | $0.0030767814 |
| queue-poison-message | 60 s | deadline_exceeded | absent / unknown | false | false | 6 / 7 | $0.0030895722 |
| notifications-timeout-config | 0 s | deadline_exceeded | absent / unknown | false | false | 7 / 8 | $0.003015913824 |
| notifications-timeout-config | 60 s | deadline_exceeded | absent / unknown | false | false | 4 / 5 | $0.0016473798 |

Both policies therefore had 0/2 ordinary completions, 0/2 valid reports, 0/2
strict RCA and 0/2 remediation matches; the observed difference in each count
was zero. Strict RCA and remediation are false here because no valid completed
report exists; this does **not** establish that an unseen diagnosis would have
been wrong. Harmful-action scoring has no valid-report denominator. There were
no recorded report-submission attempts in any of the four transcripts.

In both reserve-60 investigations the transcript recorded `time reserved for
final report`, followed by another request intent; that request was interrupted
by the outer deadline. The marker arrived after an in-flight request or tool
batch returned, not necessarily exactly at the 60-second boundary. Thus the
reserve did activate in these two observations, but did not interrupt an
in-flight request or guarantee time for the final response. No completed forced
report was produced. The existing rule remains that a forced report with
`budget_exhausted` status is not an ordinary strict success.

## Cost and provider evidence

The ledger recorded 23 measured parsed responses totaling **$0.010829647224**
and four unknown request reservations totaling **$0.044**. No reservation was
still pending and no 402 stop was recorded. The four investigations each had
an interrupted request, so all four have billing uncertainty; unknown does not
mean free. The parsed responses reported Darkbloom 21 times and Xiaomi twice;
failed request providers are not established by those response counts. Parsed
charges and retained reservation bounds are not an invoice.

The scorecard's parsed-cost `complete` label covers its recorded successful
response costs; it must be read with its separate billing-uncertainty flag. The
small, targeted sample, same-host observations, request latency, nonidentical
live tool outputs and changing provider conditions limit interpretation. There
is no basis here for a calibrated effect estimate, provider ranking or claim of
general improvement.

## Reproduction and evidence

The clean checkout at `/workspace/prod-pager-finalization` ran the explicit
`--execute` command recorded in [E18](EVIDENCE.md#e18-finalization-reserve-pilot-2026-11-14).
After completion, the offline analyzer was run without model calls or fault
injection:

```bash
PYTHONPATH=bench:agent /workspace/prod-pager/.venv/bin/python scripts/analyze_campaign.py \
  /workspace/prod-pager-finalization/runs/m6-finalization-20261114 \
  --out runtime/m6-finalization-analysis.json
```

The [pilot evidence archive](../evidence/m6-finalization-20261114.tar.gz),
SHA-256 `7ea8ccfd1536a83a585f19a313e6f7a3814f45b28c3031baf48c2a97b6afe988`,
contains the source and prospective plan, condition manifests, request and
result artifacts, shared ledger, scorecard, controller log and offline analysis.
Its 63 indexed files passed secret-policy and member-size checks; archive
readback found no hash mismatches or redactions. The largest member was 330,264
bytes, below the 32 MiB per-member limit. The report and raw evidence retain all
four observations without reruns or post-hoc policy changes.

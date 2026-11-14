# Prospective finalization-reserve pilot

This is a **targeted two-fault pilot**, selected after observing deadline outcomes
in the MiMo reference cohort. It is not a blind accuracy benchmark and does not
replace or alter the reference cohort. It runs only after that cohort and M5
have ended and after the budget preflight below passes. Nothing in this document
is evidence that the pilot ran or succeeded.

The fixed source specifications are original index 0 (`queue-poison-message`)
and index 4 (`notifications-timeout-config`), including their exact seeds, loads,
noise and offsets. Each is a new physical injection with two concurrent MiMo
`tool_agent` conditions, both with runbooks. One condition uses
`reserve_final_seconds=0`; the other uses 60. The two conditions share the same
ongoing fault. Their policy and artifact IDs differ; model, ordered approved
providers, prompt/tools, and the 30-call, 120-second, 4096-output-token, 64 KiB
and one-HTTP-attempt limits match. The new policy may force finalization at node boundaries after tool batches. An
in-flight request cannot be interrupted by the reserve, and a shorter outer
deadline may preempt it, so a 60-second reserve does not guarantee a report. A forced-final report remains
`budget_exhausted` and the existing strict scorer does not count it as a normal
completed success.

The separate campaign cap is $0.15 in conditional local reservations. Before
preparation and again immediately before execution, the harness requires exactly
at least three distinct completed prior campaign ledgers, in this order: MiMo
reference, every M5 attempt, and MiMo compatibility. It also requires the latest completed Liquid batch;
that batch's `prior_charges` must already include the earlier Liquid batch and
compatibility journals, so they are not counted a second time. The harness sums
measured charges and retained unknown reservations, rejects active reservations
and 402 stops, checks the Liquid batch totals against its settings, and refuses
if the prior sum plus $0.15 exceeds the authorized $2 new-work ceiling. The
operator must supply and verify the intended M5 and compatibility ledger paths
and the latest Liquid lineage; a missing ledger is never assumed to cost zero.
Liquid settings and SQLite rows must match the manifest and exactly the 20
selected MiMo tool-agent paths. Prior unknown requests must retain at least
their full reservation. These snapshots are not an atomic global lock across
separate jobs: run the paid jobs sequentially and keep the inputs closed and
unchanged through execution. Local reservation limits remain conditional
on the advertised price bounds, not a provider-invoice guarantee.

After the source run finishes normally, first create a new immutable prospective
selection with `--prepare`, providing `--source`, `--selection`, ordered
`--prior-ledger` arguments covering every M5 attempt and `--liquid-batch`. The file records both selected
specifications, exact source and price hashes, a clean candidate Git HEAD and
hashes of the pilot and agent/runner implementation files, raw ledger hashes and readable request rows for the prior
ledgers, and Liquid manifest/settings snapshots. Those snapshots are embedded in
the selection retained under the new campaign's provenance; avoid placing this
local operational evidence in a public site without review. Then, only after
review and an explicit decision to run, use the same inputs with `--execute`
and a new `--out` directory. `--execute` rechecks all source and budget evidence
and refuses implementation changes, a dirty candidate checkout, changed
prior evidence, existing output or automatic reruns. The candidate graph is
intentionally different from the old source because it implements the reserve;
matching prompt, tool and baseline hashes does not make their implementation
code identical. The added reserve field changes saved budget and condition
identity even when it is zero; existing checkpoints and campaign resumes can
fail closed on configuration drift. Use a fresh output and do not migrate old
snapshots. No Haiku request is
part of either condition. The benchmark runner reverts each injected fault and
stops load before moving to the next; failed and unstarted outcomes remain in the
manifest and scorecard.

Report all four planned condition rows, including physical detection misses,
missing reports, status, schema/citation validation, time, request counts,
measured cost coverage and retained unknown allowances. Compare the two policies
only as paired observations of these two targeted faults; the selection and
shared system are substantial limitations. Do not treat a forced report as an
ordinary completion, infer calibration or general accuracy from two faults, or
promise improved completion. Preserve the source cohort, plan, hashes and raw
artifacts separately from the historical 20-case evaluation.

# Local rollback demonstration

This harness performs real writes in the Pager lab and calls the selected model
provider. It resets the lab, injects the `orders-bad-deploy-pricing` fault,
waits for a critical alert, and runs the investigator while the fault is active.
It does not manufacture a report or force a rollback recommendation. If the
investigation does not produce a valid cited rollback proposal for `orders`, the
demonstration stops and records the outcome. Rollback parameters may contain
`from_version`/`to_version` (or `from`/`to`) only when they match the current
and previous ledger versions. Duplicate aliases and other parameters are
rejected. The supplied constraints and report hash are retained in the signed
proposal; execution uses the approved ledger snapshot.

Run it only after other campaigns and lab jobs have stopped. Follow `CLOUD.md`
for the Compose file, k6, and credentials. The selected provider may incur API
charges. The harness constructs the OpenRouter client before injecting a fault,
uses a 120-second investigation deadline, one attempt per request and at most
4096 output tokens per request. It sets 30 calls and a 96 KiB maximum request envelope. An earlier
64 KiB attempt stopped when its envelope reached 66,225 bytes after 21 parsed
calls (101.9 seconds), with no report or action; its measured ledger total was
$0.00961729956. A separate 96 KiB attempt reached the 120-second deadline after
29 parsed calls and 38 tool calls; its final call started at about 91.7 seconds
and was interrupted. It produced no report or action, and its ledger retained
$0.01129282209 measured plus one $0.011 unknown reservation. Both attempts
remain part of the shared budget accounting.

A prospective third, separately labeled attempt can set
`--reserve-final-seconds 60 --allow-budget-exhausted` to give the final report
call more time and explicitly permit a valid cited budget-exhausted report for
operator review. This setting demonstrates the action workflow if the report,
approval and recovery checks pass; it does not turn budget exhaustion into an
investigator success. A complete report remains required by default, and the
third attempt may also fail.
The approved route is GLM 5.3 Flash through the ordered provider list
`morph,relace,darkbloom`; fallback is limited to those providers. The conservative conditional bound is $0.011 per
request and $0.33 total for this demo. These are pricing assumptions, not a
provider-enforced spending limit. The demo uses the campaign SQLite budget ledger mechanism in its own retained
`budget.sqlite`: every request is reserved before it is sent, measured charges
are settled, and failed or interrupted calls retain their reservation. This
ledger does not automatically subtract prior compatibility charges. Keep the
total of this demo and prior checks within the separately approved budget.
Before M5, recheck the shared $2 envelope against the closed MiMo and Liquid
studies and all compatibility checks, including unknown reservations. The $0.33
M5 reservation reallocates unused funds; it does not change the MiMo study
reservation. After M5, start M6 only if its full $0.15 reservation fits the
remaining shared budget. A Python with Playwright and a
usable Chromium browser and Playwright's FFmpeg binary are also needed. Install
the recorder with `python -m playwright install ffmpeg` using the browser Python.
For a workspace-owned cache, set `PLAYWRIGHT_BROWSERS_PATH` during installation
and retain that setting when launching the demo. The demo takes the same project-wide
lab lock as the benchmark campaign before creating artifacts or injecting a fault.
The script does nothing to the lab unless `--automated-demo` is supplied.
Before the fault, it validates the existing public price snapshot at
`runtime/provider-prices-20261114.json` (or `--price-snapshot PATH`) against
the approved provider maxima and the conditional request bound. At the configured 98,304-byte maximum,
the allowed prompt and completion price maxima imply $0.010469376 per request,
under the conditional $0.011 bound; provider framing and tokenization remain
assumptions. The snapshot
and its SHA-256 are retained with the run. The execution worker inherits and
validates the parent's lab lock; a standalone worker must acquire that lock.

```bash
PYTHONPATH=agent:bench .venv/bin/python scripts/demo_rollback.py \
  --automated-demo --out runs/m5-rollback-demo \
  --backend openrouter --model z-ai/glm-5.3-flash --providers morph,relace,darkbloom \
  --max-request-bytes 98304 --request-cost-bound 0.011 --total-cost-cap 0.33 \
  --browser-python /path/to/python-with-playwright
```

The output directory must not already exist. To accept a report whose
investigation exhausted its budget, explicitly add `--allow-budget-exhausted`;
this is recorded with the proposal. A Playwright browser enters the local token
and approves under the label **automated demo operator**. This is an automated
local operator approval, not a human approval. A screenshot and video of the automated approval are saved to the run directory;
the token input is masked. The token and journal signing
key live in a temporary private directory under `runtime/`, which is removed on
normal exit; they are not included in the run artifacts or passed in URLs.

The executor runs in a child process that exits immediately after completing the
rollback and recording its deploy ledger entry, before finalizing its action
journal. The parent reopens the journal and reconciles only if the version, configuration,
and ledger marker match, then tests that another execution is rejected; the
executor is not restarted. It
runs the lab health gate while load continues and records its actual outcome.
The runner finally reverts the injected fault and stops load, including on a
failed demonstration. `demo.json`, action log, before/after metric snapshots,
report, transcript, alerts and runner results are retained under the run
directory. An incomplete detection, report, rollback or health gate is a
failure, not evidence of recovery. The recorded live attempt is described below.

## Recorded local outcome

The separately labeled reserve attempt completed the local action workflow:
an automated operator approved a valid cited `budget_exhausted` report, the
worker was intentionally stopped after the rollback write, reconciliation
verified the result, duplicate execution was rejected, and the lab health gate
passed. The report's service, mechanism and proposed action matched the fault's
recorded fields, while the strict completion-based scores remain false. See
[E17](EVIDENCE.md#e17-guarded-rollback-and-crash-recovery-2026-11-14)
for all three attempts, costs, evidence and limitations.

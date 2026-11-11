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
4096 output tokens per request. It sets 30 calls and a 64 KiB request limit.
For Claude Haiku 5.5 the reserved cost bounds are $0.015 per call and $0.45
total; for GLM 5.3 Flash they are $0.01 per call and $0.30 total. These are
caller-supplied upper-bound assumptions, not guarantees of provider billing.
Other models require both `--request-cost-bound` and `--total-cost-cap`. A Python with Playwright and a usable Chromium browser is also needed.
The script does nothing to the lab unless `--automated-demo` is supplied.

```bash
PYTHONPATH=agent:bench .venv/bin/python scripts/demo_rollback.py \
  --automated-demo --out runs/m5-rollback-demo \
  --backend openrouter --model anthropic/claude-haiku-5.5 --providers anthropic \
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
journal. The restarted process reconciles only if the version, configuration,
and ledger marker match, then tests that another execution is rejected. It
runs the lab health gate while load continues and records its actual outcome.
The runner finally reverts the injected fault and stops load, including on a
failed demonstration. `demo.json`, action log, before/after metric snapshots,
report, transcript, alerts and runner results are retained under the run
directory. An incomplete detection, report, rollback or health gate is a
failure, not evidence of recovery. This script has not yet been run live.

# AGENTS.md

Guidance for coding agents (and people) working in this repo. Read
[README.md](README.md) and [docs/DESIGN.md](docs/DESIGN.md) first.

## Rules

1. **No number without evidence.** Users, uptime, latency, accuracy, cost: a
   figure counts only with an entry in [docs/EVIDENCE.md](docs/EVIDENCE.md)
   (date, commit, host, exact command, n, raw file, limits). Report every
   incident run, including failures. Model results are claims only after a live
   run; unit tests with a scripted model prove wiring, not quality.
2. **Run checks and quote their real output.** `make test`, `make lint`,
   `make typecheck`, and `make test-integration` when the lab changes.
3. **Never tune alert thresholds to make a fault page.** Change the fault or the
   lab ([ADR-0005](docs/adr/0005-calibrate-faults-not-alerts.md)).
4. **Keep the investigator blind and read-only.** `pageragent` never imports
   `pagerbench`; tools are on the `READ_ONLY_TOOLS` allowlist; the DB role is
   `pager_ro`; ground truth is written after investigations. Tests enforce all
   of these.
5. **Memory is scarce.** The reference laptop has 8 GB. Keep `mem_limit` on
   every container, keep Grafana opt-in, run one long job at a time, and
   `make down` afterwards.
6. **No secrets in the repo.** Keys (`OPENROUTER_API_KEY`, `ANTHROPIC_API_KEY`)
   come from the environment. `runs/`, `runtime/`, `.env` are git-ignored.
7. **Spend deliberately.** Live runs cost money. Use `--max-cost-usd`, and say
   what you spent.

## Setup and commands

```bash
scripts/bootstrap.sh                 # uv sync --frozen, or pip if uv is missing
make up | make down | make nuke      # lab lifecycle (nuke deletes volumes)
make test | make test-agent          # offline tests
make lint | make typecheck
make faults                          # catalogue with ground truth
make detect FAULTS=<id> REPS=1       # detection only
make eval FAULTS=<id> BACKEND=openrouter MODEL=<model>
make score RUN=runs/<dir>
.venv/bin/pagerbench compare <scorecardA> <scorecardB>
.venv/bin/pagerops --help            # approval-gated rollback
```

Changing dependencies: edit `pyproject.toml`, then `uv lock` (uv 0.13.5).

## Code map

- `agent/pageragent/`: public API in `__init__.py` (`investigate`,
  `validate_report`, `make_model`, `load_evidence_ids`, `Budget`,
  `ModelError`). `graph.py` is the loop, `investigation.py` runs one
  investigation and writes its files, `checkpoint.py` holds the run identity
  and request journal, `tools/` the read-only tools, `schema.py` the report and
  taxonomy, `openrouter.py`/`llm.py` the model clients.
- `bench/pagerbench/`: `faults/catalog.py` (faults and ground truth),
  `runner.py` (incident protocol and conditions), `agents.py` (conditions →
  agent calls), `scoring.py`, `compare.py`, `stack.py` (reset, health gate),
  `deploys.py` (deploy and flag ledger).
- `bench/pagerops/`: proposal, HMAC-signed approval journal, executor, web page.
- The bench keeps its own copy of the taxonomy; a test keeps the two identical.

## Known traps

- **Tempo** can be OOM-killed replaying its WAL after an unclean VM stop.
  Remove the `pager_tempodata` volume and restart it.
- **Tempo trace ids** lose leading zeros in search results; the tools re-pad
  128-bit ids to 32 hex characters.
- **Reset timeouts** usually mean an alert series leaked between incidents.
  `stack.reset_alerting` deletes probe series and waits for alerts to clear.
- **Rootless Docker on Linux** may not enforce container memory or CPU limits,
  which changes fault severity. Record the host in every evidence entry.
- **Postgres connections** peak near the 45-connection limit during
  `db-heavy-query` (40 of 45, E10).
- **Spend caps** need a backend that reports cost per response (OpenRouter).
  A condition starts only if spend so far plus its worst case
  (`--max-llm-calls` × `--max-request-cost-usd`, default $0.015) fits under
  the cap. A run stops on HTTP 402 (out of credits) or Ctrl-C and marks the
  rest unrun.

History before the November 2026 cleanup (product site, desktop launchers,
per-study scripts and reports) is at tag `archive/product-0.2`.

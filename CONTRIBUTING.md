# Contributing

How to run the benchmark lab, where the code lives, and the rules for changes. To use Pager
on your own system, see [docs/QUICKSTART.md](docs/QUICKSTART.md).

## Run the benchmark lab

Requirements: Docker (Compose v2), Go 1.27, Python 3.12+, k6. The lab used
about 320 MiB idle and 360–440 MiB at 20 requests/s (E1, E2, measured before
the dataset grew to 2M orders), so it fits on an 8 GB laptop.

```bash
scripts/bootstrap.sh           # .venv with the project and dev tools
make up                        # build and start the lab
make faults                    # the 26 faults and their ground truth
make detect FAULTS=db-missing-index   # inject, wait for the page, revert
```

Run the agent on a fault (`make eval` uses OpenRouter unless `BACKEND=anthropic`):

```bash
export OPENROUTER_API_KEY=...
make eval FAULTS=flag-new-pricing BACKEND=openrouter MODEL=z-ai/glm-5.3-flash
make score RUN=runs/<timestamp>
make down
```

Compare configurations on the same incidents, with a spend cap:

```bash
.venv/bin/pagerbench run --faults all --agent llm --backend openrouter \
  --model z-ai/glm-5.3-flash --strategies tool_agent,single_prompt \
  --no-runbooks --max-cost-usd 1.00
```

Checks that need no lab or API key:

```bash
make test        # Python, Go and alert-rule unit tests
make lint
make typecheck
```

## Repository layout

| Path | What |
|---|---|
| `sut/` | The seven Go services (one binary, seven roles) |
| `deploy/` | Compose file, Prometheus rules and tests, Alertmanager, Loki, Tempo, Postgres init |
| `bench/pagerbench/` | Fault catalogue, incident runner, scorer, CLI |
| `bench/pagerops/` | Approval-gated rollback tool |
| `agent/pageragent/` | The investigator: graph, tools, report schema, model clients |
| `runbooks/` | Generic per-alert runbooks the agent can read |
| `evidence/` | Raw results behind every number |
| `docs/` | [Results](docs/RESULTS.md), [design](docs/DESIGN.md), [evidence ledger](docs/EVIDENCE.md), [decisions](docs/adr/README.md) |
| `site/` | Static project page built from the E14 and E24 evidence (`make site-data`, `make site`) |

## Rules for changes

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

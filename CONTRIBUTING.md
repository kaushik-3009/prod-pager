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

## Pull requests

Read [AGENTS.md](AGENTS.md) first: no number without an evidence entry, never tune alert
thresholds, keep the investigator read-only, and quote real check output.

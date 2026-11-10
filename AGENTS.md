# AGENTS.md

Instructions for coding agents working in this repo. Current state and next
steps are in [docs/handoff.md](docs/handoff.md); read it first. The plan is
[docs/DESIGN.md](docs/DESIGN.md), and every claimable number is in
[docs/EVIDENCE.md](docs/EVIDENCE.md).

## Rules that override convenience
1. **Never invent numbers** (users, uptime, throughput, latency, accuracy, cost).
   A result counts only with an EVIDENCE entry: date, commit SHA, hardware/config,
   exact command, input size, raw output, limitations. If something needs
   infrastructure you lack, build a local reproducible harness and mark the live
   run **PENDING**.
2. **Never claim a check passed without its real output.** Run unit, integration,
   lint, typecheck and benchmark checks as separate commands and report each.
3. **Memory is scarce (8 GB laptop).** Keep `mem_limit` on every container, do not
   add services lightly, keep Grafana opt-in, run one long job at a time, and
   `make down` when finished.
4. **Do not tune alert thresholds to make a fault page** (ADR-0011). Change the
   fault or the system and record why.
5. **The agent must never see ground truth** (I3) and must stay read-only (I1).
   `pageragent` must not import `pagerbench`; tests enforce this.
6. **Do not commit secrets.** API keys (`OPENROUTER_API_KEY`, `ANTHROPIC_API_KEY`) come from the environment. `.env`,
   `runtime/`, `runs/` and `agent.db` are git-ignored.
7. **Live model results are claims.** An unrun backend is untested, however clean its unit tests. Record provider, model and measured cost per incident, report every incident, and never compare models unless prompt, tools, budgets and incidents match (docs/handoff.md).
8. Milestones go end to end in order (DESIGN §12). Make small commits, add an ADR
   for a significant tradeoff, and end each milestone with a report covering what
   changed, test and benchmark output, limitations, evidence-backed resume
   bullets and the next most valuable measurement.

## Commands
```
python3 -m venv .venv && .venv/bin/pip install -e .
make up | make down | make nuke         # stack lifecycle
make test-unit                          # Go + Python + promtool
make test-agent                         # agent tests only, offline
make lint && make typecheck             # ruff, golangci-lint, go vet, mypy --strict
make test-integration                   # needs the stack up
make faults                             # fault catalogue with ground truth
make detect FAULTS=all REPS=1 SEED=1    # detection runs (hours for all)
python -m pagerbench summarize runs/<dir>
```

## Where things are
- `sut/` Go services. `deploy/` Compose, Prometheus rules (`rules/slo.yml`,
  tested in `tests/slo_test.yml`), Alertmanager, edge probe, Postgres init.
- `bench/pagerbench/` faults (`faults/catalog.py`), `runner.py`, `stack.py`
  (reset, health gate), `__main__.py` CLI.
- `agent/pageragent/` `graph.py` loop, `tools/`, `schema.py`, `prompts.py`,
  `llm.py`, `registry.py`. Tests in `agent/tests/`.
- `docs/ADR/` decisions 0001–0014. `evidence/` committed raw outputs.

## Conventions
- Python is typed (`mypy --strict`), formatted by ruff. Go uses golangci-lint.
- Tool outputs shown to the model are capped at 6,000 characters and numbered
  as evidence ids; reports must cite ids that exist.
- Closed vocabularies (`Mechanism`, `ActionType`) are copied into `pageragent`;
  a test keeps the copy identical to `pagerbench`. Change both together.
- Runbooks are generic per alert. Do not put fault-specific hints in them.
- Commit messages: short imperative subject, an explanatory body when the reason
  is not obvious, and the attribution trailer your tooling provides.

## Gotchas
See "Known issues and traps" in docs/handoff.md (Tempo WAL, trace-id padding,
reset timeouts, OrbStack being stopped by other projects).

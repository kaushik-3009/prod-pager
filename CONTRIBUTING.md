# Contributing

Pager is a research lab with strict evidence and safety boundaries. Before
changing code or product copy, read `AGENTS.md`,
[the handoff](docs/handoff.md), [the design](docs/DESIGN.md), and
[the evidence ledger](docs/EVIDENCE.md). Preserve historical results and
distinguish implemented features from planned work.

## Local setup

The recorded development environment uses Python 3.12, Go 1.27.4, uv 0.13.5,
Docker Compose and golangci-lint 2.15.0. From a checkout:

```bash
scripts/bootstrap.sh
make test-agent
make test-unit
make lint
make typecheck
```

These are separate checks. Do not claim they passed without capturing their
actual output. For stack changes, run `make up`, `make test-integration`, then
`make down`; the integration check requires the local stack. The repository
has not established compatibility guarantees for other runtimes or platforms.

Do not make paid provider calls for routine development. Live requests require
environment-provided credentials and can incur charges. The manually dispatched
provider smoke workflow is also paid. Keep API credentials out of source,
artifacts, prompts and logs.

Preserve the read-only investigator boundary and keep benchmark ground truth
out of agent inputs. Do not add writes to investigation tools. Keep the
operator approval and rollback path separate, local and explicit. Retain failed
and incomplete measurements; never retry over a recorded result to improve it.

Project contributions are licensed under the [MIT License](LICENSE). Third-party
dependencies retain their own licenses and attribution requirements.

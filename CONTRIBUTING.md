# Contributing

Read `AGENTS.md`, `docs/handoff.md` and `docs/DESIGN.md` before changes.
Install Python 3.12, Go 1.27.3, uv 0.13.5, Docker with Compose, and
golangci-lint 2.15.0. Run `scripts/bootstrap.sh` to install the locked Python
runtime and development dependencies. `uv lock` updates the lock when
requirements change; review the full diff and run `uv sync --frozen --extra dev`.
The lock captures the existing environment, not a compatibility promise for
other Python versions or platforms.

Run `make test-unit`, `make lint`, and `make typecheck` separately. For changes
that touch the stack, run `make up`, `make test-integration`, and `make down`.
Keep the memory limits in Compose, avoid paid provider calls unless explicitly
chosen, and follow the evidence rules in `AGENTS.md`. CI separates offline
checks from stack integration; its manually dispatched paid smoke workflow
requires an `OPENROUTER_API_KEY` environment secret and incurs provider charges.

Project contributions are licensed under the [MIT License](LICENSE). Third-party
dependencies retain their own licenses and attribution requirements.

# ADR-0013: One config file, tools chosen by configured source

Status: Accepted (2026-11-18)

## Context
The agent was welded to the benchmark lab: its prompt named the lab's services,
its tools assumed the lab's addresses and Postgres tables, and it ran only from
the benchmark. To be useful as an open-source tool it must run against anyone's
monitoring stack without code changes, and the benchmark must not change.

## Decision
- **`pager.toml`**, read with the standard library (`tomllib`), so no new
  dependency. Every source is optional. Secrets are never in the file: `*_env`
  fields name environment variables.
- **A tool is offered only when its source is configured** (`registry.NEEDS`).
  Every tool is still on the reviewed read-only allowlist. Tools that depend on
  the lab's own recording rules or tables (`dependency_health`, the change
  ledger) are off unless the config enables them.
- **The prompt is built from the config**: the system's name, description and
  service graph, and the sources that exist. The lab keeps its exact prompt and
  tools (`lab_config()`, enforced by a test), so benchmark results stay comparable.
- **`pager serve`** is a small standard-library HTTP server. It only queues
  alerts; investigations run one at a time on the main thread (the deadline
  uses SIGALRM). An alert group seen again within the cooldown is skipped.
- **Outputs** are a Markdown file, a JSON webhook and a Slack-format incoming
  webhook, which several chat tools accept. Delivery failures are reported,
  never raised, and webhook URLs never reach logs.
- **Models**: OpenRouter and Anthropic as before, plus any OpenAI-compatible
  API with a standard request body and an optional key, so a local model works.

## Consequences
- The same code serves the benchmark and real systems; the lab is one config.
- Prometheus-compatible, Loki and Tempo APIs work as they are. Other backends
  need their own tools (docs/INTEGRATIONS.md).
- One investigation at a time keeps cost and load predictable; a burst of
  alert groups waits in a bounded queue (503 when full).

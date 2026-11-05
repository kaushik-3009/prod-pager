# ADR-0002: Go single binary for the system under test, Python for agent and benchmark

- Status: Accepted (2026-11-05)

## Context
The SUT needs 7 services plus a fake third-party provider, and each must emit
Prometheus metrics, OTLP traces and logs. The memory budget is about 48 MB per
service (ADR-0001). The agent side needs LLM SDKs, LangGraph, pydantic and quick
iteration on prompts and scoring.

## Decision
1. **SUT in Go: one module, one static binary, one image, with the role chosen by
   `ROLE` env.** Each service gets its own container, process, port, metrics and
   service name in traces. The binary contains every role's handlers but runs only one.
2. **Cross-compile on the host** (`CGO_ENABLED=0 GOOS=linux GOARCH=arm64`) and copy
   the binary into a `scratch`-based image. No Go build container runs inside the VM.
3. **Agent, benchmark runner, scorer and chaos CLI in Python 3** with `ruff` and `mypy --strict`.

## Alternatives considered
- **All Python (FastAPI).** Simpler, one language. But each uvicorn process idles at
  about 45–70 MB with OTel loaded, which is 8 × ~60 MB ≈ 0.5 GB. Python's GIL and
  async also make some faults behave unrealistically. CPU throttling and connection
  pool exhaustion behave differently under an event loop than under a goroutine
  per request, and Go's behavior is closer to typical production services.
- **One image per service.** More realistic build pipeline, but 8× the image
  storage and build time on a disk with about 20 GB free. Per-service *versions*
  still exist: a "deploy" changes `ROLE`-specific config and an image tag in the
  ledger. Code regressions are injected by build tags/flags baked into a separate
  image tag (`pager-sut:v2-bug-*`), so a rollback is a real image change.
- **Go agent.** The LLM and agent-framework ecosystem is Python-first, and the
  agent is not hot-path code.

## Consequences
- Idle RSS per service is expected at about 10–20 MB. This is measured in
  EVIDENCE.md, not assumed.
- Shared code means a bug in common middleware affects all services. That is
  acceptable, and arguably realistic since most companies share a service framework.
- Two toolchains to lint and type-check. The Makefile runs them as separate targets.

## Interview defence
"Each service is its own process with its own resource limits and identity, so
from the observability and fault point of view they are independent services.
Sharing a binary is a packaging decision, not an architectural one. It saved
about 400 MB of RAM and most of the disk I'd otherwise spend on images."

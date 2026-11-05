# Pager

An AI on-call agent that investigates production alerts and proposes
human-approved fixes, together with the breakable microservice system and
benchmark used to measure it. See [docs/DESIGN.md](docs/DESIGN.md).

Status: **Milestone 1 done** (system under test + observability + SLO alerts).
Numbers are only in [docs/EVIDENCE.md](docs/EVIDENCE.md).

## Quickstart (Docker/OrbStack, Go ≥1.23, k6)
```
make up            # build + start (~330 MiB idle); `make up-ui` adds Grafana :3000
make smoke         # request flow, metrics, cross-service trace, log correlation
make test-integration  # + stop a service, verify page and resolve
make load          # k6 baseline (RATE=20 DURATION=2m)
make down          # or `orb stop` to free all VM memory
```
Checks are separate targets: `make test-unit` (Go + promtool rule tests),
`make lint`, `make typecheck`.

Ports (localhost only): gateway 8080, Prometheus 9090, Alertmanager 9093,
Loki 3100, Tempo 3200, alert sink 8099.

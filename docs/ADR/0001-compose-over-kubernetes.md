# ADR-0001: Docker Compose instead of local Kubernetes (kind/k3d)

- Status: Accepted (2026-11-05)

## Context
The brief allows kind/k3d or Docker Compose. The development host is an Apple M2
with **8 GB RAM**, shared with an IDE and a browser. OrbStack caps its VM at about
4 GB. The benchmark has to run 100+ incidents back to back without host swapping,
because swapping would distort latency signals and therefore the agent's evidence.

Measured or published idle footprints (order of magnitude):
- A kind control plane (etcd, apiserver, controller-manager, scheduler, kubelet,
  CoreDNS, kube-proxy) idles at about 500–700 MB before any workload runs.
- k3d/k3s is lighter, at about 350–500 MB.
- Compose adds zero control-plane memory. The Docker daemon is already running.

## Decision
Use Docker Compose v2 with a `mem_limit` on every container. The opt-in UI goes
behind a profile.

## Consequences
**Gains**
- About 0.5 GB of RAM back for the actual system and observability stack. That is
  the difference between the stack fitting in the VM and not fitting.
- Faster resets between incidents. `docker compose up -d --no-deps <svc>` takes
  about 1 s, versus pod rescheduling plus image pulls.
- Simpler fault injection through the Docker API: `docker update --cpus`,
  `pause`, `network disconnect`.

**Losses (and how they're covered)**
- No Kubernetes objects: no `kubectl describe pod`, no ReplicaSet rollbacks, no
  HPA. The agent's tools target a small `infra` interface with `describe`,
  `restarts`, `limits` and `recent_events`. A Docker implementation exists now.
  A Kubernetes implementation could be added without touching the agent.
- Faults that only exist in Kubernetes (CrashLoopBackOff semantics, eviction,
  readiness gates, node pressure) map to container analogues: restart counts,
  OOMKilled, cgroup limits. This is a stated limitation of the benchmark.
- "Rollback" means recreating the container with the previous image tag and
  config from the `ops.deploys` ledger, not `kubectl rollout undo`.

## Interview defence
"I made the constraint explicit: 8 GB host, about 4 GB VM. A Kubernetes control
plane would have eaten the headroom the benchmark needs, and memory pressure would
have put noise into exactly the latency signals the agent reasons over. I kept the
agent portable by putting an `infra` interface between it and the runtime. The
agent asks 'describe this workload', not 'run kubectl'."

## Revisit when
The project moves to a machine with ≥16 GB, or someone needs Kubernetes-specific
fault types.

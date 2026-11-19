# ADR-0014: Kubernetes through kubectl, read verbs only

Status: Accepted (2026-11-19)

## Context
Most teams run on Kubernetes, and the first questions in an incident are about
it: which pods are failing and why, what was rolled out, what the cluster is
warning about. Clusters authenticate in many ways (client certificates,
tokens, cloud login plugins), and an investigator must never be able to
change them.

## Decision
- **Use `kubectl`, not a client library.** It already supports every
  authentication method and kubeconfig, adds no Python dependency, and
  operators know exactly what it can do. `pager.toml` names the kubeconfig and
  context.
- **Two read-only guards.** The runner refuses any verb except `get`, `logs`
  and `auth can-i` before a process starts. The recommended role
  (`deploy/kubernetes/pager-readonly.yaml`) grants get/list/watch only, and no
  Secrets or ConfigMaps. `pager check` asks the cluster (`auth can-i`) and
  fails on credentials that can create, delete, patch or read Secrets.
- **Summaries, never raw objects.** Pods with problems first (waiting reasons,
  last termination such as OOMKilled), warning events grouped with counts,
  deployments with their recent revisions as the change history, a compact
  describe that lists environment variable names but never values, log
  templates, and Argo CD sync history read from Application objects so no
  Argo login is needed.

## Consequences
- `kubectl` must be on the PATH where Pager runs.
- Reading Argo CD through the cluster sees what the Application status holds
  (the last 10 deploys by default), not Argo's full audit log.
- Testing this inside the cloud sandbox needed two test-only workarounds, both
  outside Pager: a runc wrapper, because the sandbox forbids the negative OOM
  score kubelet sets on pod sandboxes, and starting k3s without the outbound
  proxy variables (E27). kind did not run here at all (nested containers).

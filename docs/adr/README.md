# Architecture decision records

| ADR | Decision |
|---|---|
| [0001](0001-lab-stack.md) | Compose, Go services, Python agent, Redis Streams, direct OTLP, HTTP/JSON |
| [0002](0002-slo-burn-rate-alerts.md) | SLO burn-rate alerts, time compressed 12x |
| [0003](0003-faults-as-versions-and-reset.md) | Faults as versioned changes, ground-truth hygiene, per-incident reset |
| [0004](0004-ground-truth-taxonomy.md) | Ground-truth taxonomy and scoring tolerance |
| [0005](0005-calibrate-faults-not-alerts.md) | Calibrate faults, never alerts |
| [0006](0006-synthetic-edge-probe.md) | Synthetic edge probe |
| [0007](0007-agent-loop.md) | LangGraph loop, SQLite checkpoints, evidence ids, report as a tool |
| [0008](0008-model-access-openrouter.md) | OpenRouter access, providers pinned per run |
| [0009](0009-approval-gated-remediation.md) | Approval-gated remediation as a separate tool |
| [0010](0010-forced-report-and-submission-rules.md) | A report on every limit; bare citations and one-token targets |
| [0011](0011-queue-inspection.md) | Queue inspection, read-only at the client and the server |
| [0012](0012-fix-must-match-diagnosis.md) | A proposed fix must act on the report's own root cause |
| [0013](0013-config-and-integrations.md) | One config file, tools chosen by configured source |
| [0014](0014-kubernetes-through-kubectl.md) | Kubernetes through kubectl, read verbs only |
| [0015](0015-webhook-authentication.md) | Authenticated webhooks for `pager serve` |
| [0016](0016-code-changes-from-code-hosts.md) | Code changes from GitHub, GitLab and Gitea, one read-only tool |

Removed ideas: a shadow decision model (Liquid D1.1) that reviewed finished
reports approved all 10 it saw, 6 of which failed strict scoring (E16). A
final-answer time reserve made no difference in a two-fault pilot (E18).

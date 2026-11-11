# Security

Please report suspected vulnerabilities privately to the repository owner via
GitHub private vulnerability reporting if enabled. Include affected versions,
reproduction steps, and impact; do not post credentials or exploit details in a
public issue. The owner should enable private reporting in repository settings.

Provider API keys belong in environment secrets, never in commits or run
artifacts. The agent's observability access is designed to be read-only; see
`docs/DESIGN.md` for the security invariants. This is a research and portfolio
project, not a production incident response service. No security response SLA is
currently promised.

# Security

Report vulnerabilities privately through GitHub: **Security → Report a vulnerability** on this
repository. Please do not open a public issue for them.

Fixes go into the latest release.

Most relevant are reports that let Pager do more than read, or leak what it holds:

- a tool that can write to a configured system, or reach one it was not configured for;
- a credential (model key, webhook token, store or code-host token) reaching a log, a report,
  a notification or a host other than its own;
- `pager serve` accepting a webhook without the configured token or PagerDuty signature;
- alert, log or commit text that changes what Pager does beyond being read as data.

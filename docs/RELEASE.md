# Release checklist

- Review changes, the [third-party dependency and attribution inventory](THIRD_PARTY.md),
  and security reports. The project is licensed under MIT.
- Run unit, lint, typecheck and integration checks separately, recording failures
  and environment limitations. Check CI on the exact release commit.
- Verify evidence-backed claims against `docs/EVIDENCE.md`; mark unrun live
  checks pending. Paid provider checks require an explicit decision and budget.
- Review the changelog and version, ensure secrets and generated runs are absent,
  and document any migration or compatibility considerations.
- Tag and publish only after owner review; retain links to relevant check outputs.

## Portfolio artifact and hosting

The site workflow builds and validates pull requests, matching pushes to `main`,
and manual runs, and uploads the
`portfolio-site` artifact to the workflow run. Download it from the run's
Artifacts section with an account that can access the private repository.
Pull-request runs skip public deployment even when hosting is enabled. GitHub Pages configuration has returned
HTTP 403 for the earlier integration. The public portfolio is now deployed at
[prod-pager.vercel.app](https://prod-pager.vercel.app) using the Vercel CLI; see
[E19](EVIDENCE.md#e19-vercel-production-deployment-2026-11-14).
GitHub Pages remains an optional alternative.
After confirming that the hosting account and repository support Pages, enable
Pages using GitHub Actions as the source and set the repository variable
`PAGES_ENABLED` to `true`; the workflow then runs its standard Pages deployment.

### Vercel CLI deployment

Build the curated website locally, then upload only `dist/site`. The Python
lab, provider credentials and raw runtime directories are outside this deployment.
The build copies `deploy/vercel.json`, preserving HTML
paths, download behavior and security headers; the two presentation pages allow
their existing inline navigation scripts.

```bash
npm install --global vercel@65.16.0
vercel login
make site-vercel
```

Use `VERCEL_PROJECT=<name>` to select a different project, or
`VERCEL=/path/to/vercel` for an explicitly installed CLI. The command creates the
named project if it is absent, and deploys to production using the signed-in
account. It does not connect a Git integration or configure automatic deployments.
After each deployment, verify the anonymous production URL, case/results data,
PDF, ZIP download and presentation navigation. No provider API key is needed.

For local OCI serving, run `make site-up` and open `http://localhost:8088`;
`make site-down` stops the separate server. The source repository remains
private.

### Follow-up campaign HTTP 402 stop

In this follow-up implementation, a structured provider HTTP 402 retains the
request's unknown-cost reservation and stops new requests, later observer waves,
and later physical incidents. Already in-flight workers finish and are recorded.
The campaign records `provider HTTP 402` as the abort reason. After external
funding is restored, an operator may resume with `--resume --acknowledge-402
"reason"`; the acknowledgement is journaled and clears only the 402 stop. It
does not clear 429 circuits, refund uncertain charges, or retry any existing
physical incident. A lab-wide project lock and a per-output parent lock prevent
concurrent campaign parents, including parents in separate worktrees. For MiMo,
the 429 circuit is keyed by the ordered provider route as a whole, not by the
individual backends in that route.

Resume compares stored arguments and condition metadata, including prompt and
tool hashes. It does not establish identical source revisions, dependencies,
container images, provider behavior, or observability conditions. Record and
compare those separately before treating campaigns as matched. Matched-selection
follow-up runs still do not support automatic resume.

### Finalization policy compatibility

The optional `reserve_final_seconds` budget field defaults to zero. Adding the
field changes saved budget and condition identity: pre-change checkpoints and
campaign resumes can reject configuration drift. Preserve historical snapshots
and their pinned source; use fresh output directories for new runs. The separate
[two-fault pilot](FINALIZATION_PROTOCOL.md) does not change the frozen 20-fault
reference study or its scoring rules.

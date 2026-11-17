# Coding agent handoff

Updated November 16, 2026 (America/New_York). This is the current continuation
point, replacing the older research-era handoff. Read `AGENTS.md` as well.

## Start here

Pager 0.2 is shipped: a product landing page, a separate incident workspace,
Windows/macOS/Linux downloads, portable offline HTML, product guides and an
8-slide presentation. The latest product polish request is complete. There is
no active benchmark or paid model job to resume.

- Repository: `kaushik-3009/prod-pager` (source visibility remains private).
- Working checkout: `/workspace/prod-pager-vercel`, branch `codex/vercel-deploy`.
- Verified local HEAD before this handoff edit:
  `8bbdd02aea0169f3592d8556e675ce7ec458a7b3`, previously pushed to `main`.
- Deployed product source: `b4d3bdef214196d2308b2872a41e01111100bb95`.
  The subsequent `8bbdd02` commit adds verification receipts; rebuilding proved
  all 33 published files identical to the deployed build.
- Landing: <https://prod-pager.vercel.app/>
- Workspace: <https://prod-pager.vercel.app/workspace.html>
- Downloads: <https://prod-pager.vercel.app/#download>

This handoff update is a documentation change after the recorded release SHA.
Check `git status`, `git log` and remote refs before making new changes. Do not
assume ignored runtime files or the current machine will survive a new session.
The original `/workspace/prod-pager` checkout contains preserved earlier user
work; do not reset, clean or overwrite it. Other worktrees hold experiment data.

## Product intent and user preferences

Pager helps engineers move from an incident signal to a cited explanation,
inspect the supporting timeline and evidence, review an optional decision-model
check, and export a useful handoff. Present agentic investigation and decision
review together; decision review does not grant execution authority.

The user wants a polished product, practical use cases and real downloads.
Keep the landing page distinct from the full workspace. Preserve the current
interactive preview, platform picker, focused content and green/lime design.
Avoid generic marketing filler, repetitive disclaimers, internal research
metadata and copy/paste server instructions in the customer experience. Keep
technical evaluation context in the source reports, with claims accurate.
Required MIT/Go license notices stay in distributions.

For substantial UI work, the user requested Terra screenshot audits, an explicit
prioritized fix list and verification at phone/tablet/desktop widths. Terra and
Luna were requested for well-scoped parallel work when useful. Avoid unnecessary
tests, generated result clutter and unrelated rewrites.

## What is implemented

- Landing has a three-stage signal/change/finding preview, accessible download
  menu and a redirect from legacy `/#workspace` on load and hash changes.
- Workspace has seven saved cases, inbox search/filters, replay controls,
  evidence inspection, report/decision views, and Markdown/JSON downloads.
  Four cases contain report material and three do not; this describes fixture
  availability, not model performance. Missing reports export as `report: null`.
- JSON exports use `schemaVersion: "0.2.0"`. Preserve their report, timeline,
  evidence and optional decision structure when extending the product.
- Portable HTML embeds all application code, styles and saved data. Native
  launchers write the embedded HTML to a private cache and open the browser;
  there is no local web daemon or Python requirement for end users.
- The developer toolchain includes a read-only investigator, evidence-cited
  reports, fault lab, offline scorer and separate local operator review tool.
  Live connectors, imported-case persistence and coding-agent review APIs are
  roadmap work, not shipped functionality.

## Repository map

| Path | Purpose / important constraint |
| --- | --- |
| `site/index.html`, `site/landing.js` | Product landing and interactions; keep JavaScript external for CSP. |
| `site/workspace.html`, `site/app.js` | Workspace, replay, citations and exports; portable builds use `window.PAGER_BUNDLE`. |
| `site/styles.css`, `site/docs.css` | Shared responsive product styling. |
| `site/data/` | Historical saved fixtures; preserve provenance and outcomes. |
| `site/assets/architecture.svg` | Architecture graphic rendered on the public site. |
| `scripts/build_site.py` | Curated public docs, link/fragment validation, secret scan and distribution build. |
| `scripts/build_desktop.py` | Self-contained HTML and deterministic cross-platform native packaging. |
| `desktop/` | Stdlib Go launcher, unit tests and license notices. |
| `deploy/vercel.json` | Static output, CSP and attachment headers. |
| `deploy/site.*` | Separate hardened local static-site container. |
| `agent/pageragent/` | Read-only investigation, providers, journal and guardrails. |
| `agent/pagercli/`, `agent/pagerops/` | Product CLI and separate guarded local operator workflow. |
| `bench/pagerbench/`, `sut/`, `runbooks/` | Faults/scoring, seven Go services and generic alert guidance. |
| `docs/`, `evidence/` | Product docs, technical history and committed verification records. |

`desktop/assets/Workspace.html` is deliberately a small checked-in build fixture.
The packager generates the real payload temporarily and restores that fixture
in `finally`. Never replace it with generated app output or ship the placeholder.
The embedded app script must run after its body markup; inline `defer` does not
provide deferred execution.

Only curated product guides, changelog and product presentation are published.
Do not restore the old 65-page internal documentation dump, research landing
page or historical run archives to public downloads. `README.html` redirects
to Getting Started; raw Markdown HTML is escaped by the site renderer.

## Build, check and deploy

Fresh development environments: use `scripts/bootstrap.sh` for the frozen uv
setup, then inspect the Makefile and CI workflows. Python requires 3.12+;
Markdown rendering is a dev dependency. The Python distribution still declares
version `0.1.0` in `pyproject.toml`; the desktop/product release is `0.2.0`.
Do not assume these versions are already unified.

Known working build in this cloud workspace:

```bash
cd /workspace/prod-pager-vercel
GO=/workspace/.tools/go/bin/go \
  /workspace/prod-pager-follow-up/.venv/bin/python scripts/build_site.py
```

This builds `dist/site`, native downloads, manifests/checksums and the optional
compatibility ZIP. System Python lacks the Markdown dependency. `/usr/bin/go`
on this host is a board game; use the actual Go compiler above (Go 1.27.4).
Caches must be writable; the packager defaults to `dist/go-cache`. If using the
shared interpreter for source CLI/tests, set `PYTHONPATH=bench:agent` to avoid
importing another checkout's editable installation.

Checks should match the change:

```bash
make test-unit
make lint
make typecheck
# In desktop/, with the real Go compiler on PATH and writable GOCACHE:
go test ./...
go vet ./...
# Only when changing the lab and after bringing it up:
make test-integration
```

Documentation-only handoff work does not require running the full suite or
paid experiments. For UI changes, check actual interactions, exports and
390/768/1440 layouts; test the generated portable artifact as well as the site.

Vercel uses manual CLI deployment; Git pushes alone do not deploy. CLI location:
`/workspace/.tools/vercel-cli/node_modules/.bin/vercel`. Authentication is
already stored outside Git; never print or commit auth files. A deployment,
when requested, uses the freshly built `dist/site`:

```bash
XDG_DATA_HOME=/workspace/.cache/vercel/data \
XDG_CONFIG_HOME=/workspace/.cache/vercel/config \
VERCEL_TELEMETRY_DISABLED=1 \
  /workspace/.tools/vercel-cli/node_modules/.bin/vercel \
  --cwd dist/site deploy --prod --yes --project prod-pager --create-if-missing
```

Project: `prod-pager`, scope `kaushik3009s-projects`. Verify the canonical public
alias after deployment; unique deployment URLs may be protected. Do not publish
the cloud environment configuration or change repository visibility. Optional
GitHub About metadata updates previously returned 403; this does not block the
live product. The README already links to it.

## Recorded validation — do not relabel as new checks

The durable release receipt is
[product-desktop-release-20261114.json](../evidence/product-desktop-release-20261114.json),
with scope and provenance in [EVIDENCE.md](EVIDENCE.md), entry E20.

- Public downloads: all five package/payload hashes matched their manifest.
- Landing preview, menu, legacy redirect, seven cases × three views,
  search/filter, replay, citations and exports passed recorded browser checks.
- All 11 rendered public page routes returned 200 at the tested widths; no
  horizontal overflow or browser errors. The portable payload is another HTML
  artifact, giving 12 HTML files among the 33 published files.
- Linux launcher executed and extracted identical portable HTML, including a
  destination path with spaces. Offline browser interactions and exports
  completed with zero network requests and errors.
- Native Go tests/vet/fixture extraction passed Ubuntu, Windows and macOS in
  [Desktop run 43663764032](https://github.com/kaushik-3009/prod-pager/actions/runs/43663764032).
- Final recorded main checks: [CI 43664238858](https://github.com/kaushik-3009/prod-pager/actions/runs/43664238858)
  and [site build 43664238904](https://github.com/kaushik-3009/prod-pager/actions/runs/43664238904)
  succeeded. The recorded Python baseline is 169 tests.
- Product deck: eight slides/pages, responsive checks at all three widths and
  print overflow checks. Public PDF matched the committed artifact.

Local-only diagnostics, if retained: `runtime/v02-live/checks.json`,
`runtime/desktop-acceptance/results.json`, `runtime/polished-deck/checks.json`,
`runtime/polish-screenshots/`. The prioritized UI audit is
[PRODUCT_POLISH_PLAN.md](PRODUCT_POLISH_PLAN.md).

## Known issues and traps

- Managed Chromium blocks `file://`. Recorded offline acceptance executed the
  actual extracted HTML using `page.set_content` with networking disabled;
  do not claim managed file-URI navigation was tested.
- Use normal verified HTTPS. If Chromium needs the managed proxy's CA handling,
  use only installed proxy CA SPKI pins (`runtime/proxy-trust-spki.txt`, if
  present); do not disable TLS verification globally.
- Prefer a dynamically allocated local HTTP port for browser testing. Earlier
  sessions occupied several fixed ports. Firefox setup was attempted but hung;
  it is not part of the recorded passing browser scope.
- Last recorded local site was on loopback port 8088; SUT was stopped with
  volumes preserved. Recheck actual container state before starting work.
- Keep container memory limits and inspect real host resources before heavy
  jobs. Do not remove guardrails merely to run more jobs in parallel.

## Model, evaluation and operator boundaries

No paid work is needed to continue the product release. New paid experiments
need an explicit task scope and budget; never restart archived campaigns merely
because credits exist. Never expose API keys or dump environment variable values.

The user's latest model preferences were OpenRouter GLM-5.3-flash as main
(Morph/Relace/Darkbloom routing), MiMo-v2.6-flash as reference, and Liquid D1.1
as an optional typed decision check through Liquid. Inspect registry/protocol
files for canonical IDs and routing before any new call. Do not make new Claude
Haiku calls. Historical Haiku records remain intact.

Preserve these invariants:

- Investigation stays read-only and cannot see injected ground truth;
  `pageragent` must not import `pagerbench`.
- Decision-model output is advisory, never a truth scorer or action approval.
- Model-call caps include finalization; deadlines propagate cancellation.
  Preserve request journals, unknown charges, provider circuits and 402 stops.
- Keep every failed, missing, cancelled and unrun outcome. Resume only with the
  original run identity and validated recovery state; never overwrite evidence.
- `pagerops` is separate and dry-run by default. Local execution requires an
  explicit approved proposal bound to exact report/source/deployment hashes,
  journal/lock checks and reconciliation for ambiguous writes.
- Do not tune alert thresholds to force successful fault detection.

Historical study context is in [MIMO20_REPORT.md](MIMO20_REPORT.md),
[M4_REPORT.md](M4_REPORT.md), [M5_DEMO.md](M5_DEMO.md),
[FINALIZATION_REPORT.md](FINALIZATION_REPORT.md) and the evidence ledger.
The reduced 20-incident study is complete; the old 100-attempt cohort remains
incomplete and archived. The M5 local automated rollback demonstration passed
its recovery gate but did not constitute a strict investigation success or
human approval. The finalization reserve pilot showed no completion improvement.
Do not turn these into general accuracy or production recovery claims.

## Next work, in priority order

Follow [ROADMAP.md](ROADMAP.md) for full acceptance criteria. These features are
not implemented yet:

1. **P0: incident-bundle import and local persistence.** Define and validate a
   bounded timestamped bundle with provenance. Add imported cases, saved notes
   and filters that survive reopening; support rename/delete and local export.
   Keep imports local unless the user explicitly initiates a remote operation.
2. **P1: read-only connectors.** Start with one alert and one telemetry source.
   Explicitly select account, incident and window; protect credentials, preserve
   source IDs and show partial-data failures in the incident record.
3. **P1: coding-agent decision handoff.** Return an explicitly selected report
   and its cited evidence through a structured interface, accept a review or
   patch proposal, and let the engineer inspect/export it. Exclude scorer truth,
   deployment authority and automatic service mutation.

Before implementing a new request, inspect current status and relevant code,
pick a bounded product slice, and retain the current release's working paths.
After implementation, run meaningful checks, record only material new evidence,
and report exactly what changed and what was actually verified. Do not repeat
completed polish, redeploy or run benchmarks just to recreate this handoff.

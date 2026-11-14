# Release validation draft — 2026-11-11

This is a record of checks, not evidence of a completed campaign or a live
provider-quality result. The checks below have different source scopes; none
establishes that later changes or a release artifact have passed all checks.
Raw local outputs and GitHub run metadata are in
[`evidence/release-checks-20261111.tar.gz`](../evidence/release-checks-20261111.tar.gz).

| Check | Source scope and command | Result and limitation |
|---|---|---|
| GitHub CI | [Run 42983620200](https://github.com/kaushik-3009/prod-pager/actions/runs/42983620200), PR head `cdb69ec55ee8deab2b0e17d7524d62158e13e98b` | Success: Python, Go, promtool, lint, types and security jobs. The Python jobs performed a frozen dev sync; security ran pip-audit and Gitleaks. PR workflows use GitHub's PR checkout semantics. |
| GitHub integration | [Run 42983620072](https://github.com/kaushik-3009/prod-pager/actions/runs/42983620072), same PR head | Success: `make up`, `make test-integration`, `make down`. This predates the supported Alpine base change. |
| Local unit checks | Working tree based on `a23c828`, with pending changes equivalent to `cdb69ec`, Go 1.27.4; `make test-unit` | Go tests passed; Python reported 116 passed; promtool reported SUCCESS. This was a dirty working tree, not a clean commit checkout. |
| Go vulnerability scan | Clean `cdb69ec`, Go 1.27.4; `cd sut && go run golang.org/x/vuln/cmd/govulncheck@v1.9.0 ./...` | No reachable vulnerabilities; the tool reported two vulnerabilities in required modules whose vulnerable code did not appear to be called. This is a point-in-time scan. |
| SUT image | `cdb69ec` plus the Dockerfile and build metadata changes later committed as `b7dfd20`; Go 1.27.4; `make image` | Build output image ID `sha256:86cea0a93107e38a3a869fe6fa70d35124ab9806d072bb7420e095394756ac0e`. Build success alone does not validate the supported base in the running stack. |
| Offline guard selection | Working tree based on `b7dfd20`, with uncommitted `bench/pagerbench/campaign.py` and `bench/tests/test_campaign.py` edits; `.venv/bin/pytest -q agent/tests/test_graph.py -k 'budget or cost or resume or oversized'` | 10 passed, 15 deselected. This selection does not validate the pending campaign changes or provider billing guarantees. |
| Python lint and types | Same working tree; `.venv/bin/ruff check bench agent scripts`, `.venv/bin/ruff format --check bench agent scripts`, `.venv/bin/mypy` | Ruff passed, 49 files already formatted, mypy reported no issues in 34 source files. The pending campaign changes are not claimed as fully validated. |

The supported-base stack integration passed on `b7dfd20` with the pending
`bf58732` Python guard changes: `pagerbench reset`, then `make test-integration`.
The receipt is `supported-base-integration.log`: a trace crossed eight services,
correlated logs were present, and stopping/restarting inventory paged and resolved.
The final Python run on `bf58732` equivalent working-tree code reported 120 passed
(`python-120.log`). These checks do not establish model diagnostic quality. The reporting-only scorecard extension was then committed as `e5b129a`; its
working-tree check reported 121 Python tests passed (`python-121.log`).
Pages deployment remains unverified. Run the full checks on the final
release commit and record their results before publishing; retain any failed or
incomplete runs as such.

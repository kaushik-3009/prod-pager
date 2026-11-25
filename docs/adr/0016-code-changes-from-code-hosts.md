# ADR-0016: Code changes from GitHub, GitLab and Gitea, one read-only tool

Status: Accepted (2026-11-24)

## Context
"What changed?" is the first question in an incident, and in the benchmark the
most common harmful fix was rolling back an unrelated deploy (E14). Outside the
lab, Pager could see Kubernetes rollouts and Argo CD syncs, but not the code
behind them: which commits went in, who made them, and which files they touched.

## Decision
- **One tool, `code_changes(service, hours)`, whatever the host.** GitHub
  (also GitHub Enterprise through `url`), GitLab and Gitea/Forgejo return the
  same summary: commits in the window, newest first, with author, title and
  changed files, then releases. The model never sees which host it is.
- **Services map to repositories in `pager.toml`**, optionally to a path in a
  monorepo and a branch. The tool only accepts configured service names (an
  enum in its schema), so the model cannot browse other repositories.
- **Read-only by construction.** Every request is an HTTP GET. The token is
  optional (public repositories need none); the docs ask for a read-only
  scope, and `pager check` confirms each configured repository is readable.
- **Bounded cost.** At most 30 commits are listed and files are fetched for
  the 10 newest (one request each on GitHub and GitLab; Gitea returns them
  with the list). Titles are capped like log lines, because commit messages
  are text written by people.
- **Say what is not filtered.** Releases belong to the whole repository; for
  a path-scoped service the output says so instead of implying the release
  touched that path.

## Consequences
- The changed-file list is what roadmap item 4 needs: checking whether a
  recent change touches the failing code path before blaming it.
- GitHub could not be reached from the test host; it is built from GitHub's
  REST documentation and marked untested against the live service (E33).
- Pull requests, deploy statuses and CI runs are not read yet.

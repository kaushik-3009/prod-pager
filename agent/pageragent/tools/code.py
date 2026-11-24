"""What changed in the code: recent commits (with the files they touched) and releases.

One read-only tool, `code_changes`, over GitHub, GitLab or Gitea/Forgejo. Every call
is an HTTP GET with an optional read-only token. Commit messages and file names are
data written by people; they reach the model capped in length, like log lines.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from functools import partial
from typing import Any
from urllib.parse import quote

import httpx

from pageragent.config import CodeHost, RepoRef
from pageragent.tools.base import Tool, ToolError, ToolResult

PAGE = 30  # commits fetched per call
SHOW = 20  # commits shown
FILES_FOR = 10  # commits whose changed files are looked up (GitHub and GitLab need a request each)
FILES_SHOWN = 5
TITLE_CHARS = 120


@dataclass
class _Commit:
    sha: str
    when: dt.datetime
    author: str
    title: str
    files: list[str] | None = None


@dataclass
class _Release:
    tag: str
    name: str
    when: dt.datetime | None


def _time(s: Any) -> dt.datetime | None:
    if not s:
        return None
    try:
        t = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.UTC)


def _get(http: httpx.Client, host: CodeHost, url: str, params: dict[str, Any] | None = None) -> Any:
    try:
        r = http.get(url, params=params, headers=host.headers(), timeout=10.0)
    except httpx.HTTPError as e:
        raise ToolError(f"{host.provider} unreachable: {type(e).__name__}") from e
    if r.status_code in (401, 403):
        raise ToolError(
            f"{host.provider} refused the request (HTTP {r.status_code}): check the token's read access"
        )
    if r.status_code == 404:
        raise ToolError(f"{host.provider}: repository, branch or path not found (or the token cannot see it)")
    if r.status_code >= 400:
        raise ToolError(f"{host.provider} returned HTTP {r.status_code}: {r.text[:200]}")
    return r.json()


def _title(message: Any) -> str:
    return (str(message or "").strip().splitlines() or [""])[0][:TITLE_CHARS]


# ---- per provider -----------------------------------------------------------------


def _github(
    http: httpx.Client, host: CodeHost, ref: RepoRef, since: dt.datetime
) -> tuple[list[_Commit], list[_Release]]:
    base = f"{host.url}/repos/{ref.repo}"
    params: dict[str, Any] = {"since": since.isoformat(), "per_page": PAGE}
    if ref.branch:
        params["sha"] = ref.branch
    if ref.path:
        params["path"] = ref.path
    commits = []
    for c in _get(http, host, f"{base}/commits", params) or []:
        info = c.get("commit") or {}
        who = (c.get("author") or {}).get("login") or (info.get("author") or {}).get("name") or "?"
        when = _time((info.get("committer") or {}).get("date") or (info.get("author") or {}).get("date"))
        commits.append(_Commit(str(c.get("sha", "")), when or since, str(who), _title(info.get("message"))))
    for c in commits[:FILES_FOR]:
        detail = _get(http, host, f"{base}/commits/{c.sha}")
        c.files = [str(f.get("filename")) for f in detail.get("files") or []]
    releases = [
        _Release(str(r.get("tag_name", "")), str(r.get("name") or ""), _time(r.get("published_at")))
        for r in _get(http, host, f"{base}/releases", {"per_page": 10}) or []
    ]
    return commits, releases


def _gitlab(
    http: httpx.Client, host: CodeHost, ref: RepoRef, since: dt.datetime
) -> tuple[list[_Commit], list[_Release]]:
    base = f"{host.url}/api/v4/projects/{quote(ref.repo, safe='')}"
    params: dict[str, Any] = {"since": since.isoformat(), "per_page": PAGE}
    if ref.branch:
        params["ref_name"] = ref.branch
    if ref.path:
        params["path"] = ref.path
    commits = [
        _Commit(
            str(c.get("id", "")),
            _time(c.get("committed_date") or c.get("created_at")) or since,
            str(c.get("author_name") or "?"),
            _title(c.get("title") or c.get("message")),
        )
        for c in _get(http, host, f"{base}/repository/commits", params) or []
    ]
    for c in commits[:FILES_FOR]:
        diff = _get(http, host, f"{base}/repository/commits/{c.sha}/diff", {"per_page": 100})
        c.files = [str(d.get("new_path") or d.get("old_path")) for d in diff or []]
    releases = [
        _Release(
            str(r.get("tag_name", "")),
            str(r.get("name") or ""),
            _time(r.get("released_at") or r.get("created_at")),
        )
        for r in _get(http, host, f"{base}/releases", {"per_page": 10}) or []
    ]
    return commits, releases


def _gitea(
    http: httpx.Client, host: CodeHost, ref: RepoRef, since: dt.datetime
) -> tuple[list[_Commit], list[_Release]]:
    base = f"{host.url}/api/v1/repos/{ref.repo}"
    params: dict[str, Any] = {"since": since.isoformat(), "limit": PAGE, "stat": "false"}
    if ref.branch:
        params["sha"] = ref.branch
    if ref.path:
        params["path"] = ref.path
    commits = []
    for c in _get(http, host, f"{base}/commits", params) or []:  # files come with the list
        info = c.get("commit") or {}
        when = _time((info.get("committer") or {}).get("date") or (info.get("author") or {}).get("date"))
        commits.append(
            _Commit(
                str(c.get("sha", "")),
                when or since,
                str((info.get("author") or {}).get("name") or "?"),
                _title(info.get("message")),
                [str(f.get("filename")) for f in c.get("files") or []],
            )
        )
    releases = [
        _Release(
            str(r.get("tag_name", "")),
            str(r.get("name") or ""),
            _time(r.get("published_at") or r.get("created_at")),
        )
        for r in _get(http, host, f"{base}/releases", {"limit": 10}) or []
    ]
    return commits, releases


FETCH = {"github": _github, "gitlab": _gitlab, "gitea": _gitea}


# ---- the tool -----------------------------------------------------------------------


def _fmt(t: dt.datetime) -> str:
    return t.astimezone(dt.UTC).strftime("%Y-%m-%d %H:%MZ")


def code_changes(
    http: httpx.Client, host: CodeHost, service: str, hours: int = 24, *, now: dt.datetime | None = None
) -> ToolResult:
    if service not in host.services:
        raise ToolError(
            f"no repository configured for {service!r}; configured: {', '.join(sorted(host.services))}"
        )
    if not isinstance(hours, int) or isinstance(hours, bool) or not 1 <= hours <= 168:
        raise ToolError(f"hours must be an integer from 1 to 168, got {hours!r}")
    ref = host.services[service]
    now = now or dt.datetime.now(dt.UTC)
    since = now - dt.timedelta(hours=hours)
    commits, releases = FETCH[host.provider](http, host, ref, since)
    full_page = len(commits) >= PAGE  # the host may have more in this window
    commits = sorted((c for c in commits if c.when >= since), key=lambda c: c.when, reverse=True)
    releases = [r for r in releases if r.when is not None and r.when >= since]
    scope = (
        ref.repo + (f" path {ref.path}" if ref.path else "") + (f" branch {ref.branch}" if ref.branch else "")
    )
    lines = [f"{service}: {scope}, last {hours} h"]
    if not commits:
        lines.append("no commits in this window")
    else:
        count = f"{len(commits)} or more" if full_page else str(len(commits))
        shown = f"; showing {SHOW}, shorten the window for the rest" if len(commits) > SHOW else ""
        lines.append(f"{count} commits, newest first{shown}:")
        for c in commits[:SHOW]:
            lines.append(f"{_fmt(c.when)} {c.sha[:7]} {c.author}: {c.title}")
            if c.files is not None:
                extra = f" (+{len(c.files) - FILES_SHOWN} more)" if len(c.files) > FILES_SHOWN else ""
                lines.append("    files: " + (", ".join(c.files[:FILES_SHOWN]) or "(none listed)") + extra)
    if len(commits) > FILES_FOR and any(c.files is None for c in commits[:SHOW]):
        lines.append(f"(changed files are listed for the {FILES_FOR} newest commits)")
    if releases:
        lines.append(
            "releases in this window (whole repository, not filtered by path):"
            if ref.path
            else "releases in this window:"
        )
        lines += [f"{_fmt(r.when)} {r.tag} {r.name}".rstrip() for r in releases if r.when]
    return ToolResult(text="\n".join(lines), raw={"commits": len(commits), "releases": len(releases)})


def make_tools(http: httpx.Client, host: CodeHost) -> list[Tool]:
    return [
        Tool(
            "code_changes",
            f"What changed in a service's code ({host.provider}): commits in the window, newest "
            "first, with author, title and the files each touched, plus releases. Use it to see "
            "whether a recent change touches the code path that is failing.",
            {
                "type": "object",
                "properties": {
                    "service": {"type": "string", "enum": sorted(host.services)},
                    "hours": {"type": "integer", "minimum": 1, "maximum": 168, "default": 24},
                },
                "required": ["service"],
                "additionalProperties": False,
            },
            partial(code_changes, http, host),
        )
    ]

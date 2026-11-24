"""code_changes over Gitea, GitLab and GitHub.

Gitea fixtures were captured from Gitea 1.22.6 and GitLab fixtures from gitlab.com (E33).
GitHub could not be reached from the test host: its fixtures follow GitHub's REST
documentation, and docs/INTEGRATIONS.md marks it "untested against the live service".
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from pageragent import prompts
from pageragent.config import CodeHost, ConfigError, RepoRef, parse
from pageragent.registry import CODE_TOOLS, READ_ONLY_TOOLS, build_tools_for
from pageragent.tools import code
from pageragent.tools.base import ToolError

FIX = Path(__file__).parent / "fixtures" / "code"


def fixture(name: str) -> Any:
    return json.loads((FIX / name).read_text())


def mock(routes: dict[str, Any], seen: list[httpx.Request]) -> httpx.Client:
    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        for suffix, body in routes.items():
            if req.url.path.endswith(suffix):
                if isinstance(body, int):
                    return httpx.Response(body, json={"message": "nope"})
                return httpx.Response(200, json=body)
        return httpx.Response(404, json={"message": "no route"})

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_gitea_lists_path_commits_with_files_and_whole_repo_releases() -> None:
    seen: list[httpx.Request] = []
    http = mock(
        {
            "/commits": fixture("gitea-1.22.6-commits.json"),
            "/releases": fixture("gitea-1.22.6-releases.json"),
        },
        seen,
    )
    host = CodeHost(
        "gitea", "http://gitea", "tok", {"orders": RepoRef("acme/shop", "services/orders", "main")}
    )
    now = dt.datetime(2026, 11, 24, 23, 45, tzinfo=dt.UTC)
    res = code.code_changes(http, host, "orders", 2, now=now)
    assert res.text.splitlines() == [
        "orders: acme/shop path services/orders branch main, last 2 h",
        "2 commits, newest first:",
        "2026-11-24 23:08Z bfb6595 Lee Build: orders: tests for bulk discount",
        "    files: services/orders/pricing_test.go",
        "2026-11-24 22:38Z e2cf8a0 Dana Ops: Refactor bulk discount calculation (#412)",
        "    files: services/orders/pricing.go",
        "releases in this window (whole repository, not filtered by path):",
        "2026-11-24 23:38Z orders-v1.4.0 Orders 1.4.0: bulk discounts",
    ]
    q = seen[0].url.params
    assert (q["path"], q["sha"], q["limit"]) == ("services/orders", "main", "30")
    assert seen[0].headers["Authorization"] == "token tok"
    assert len(seen) == 2  # Gitea returns files with the list: no request per commit
    assert all(r.method == "GET" for r in seen)


def test_gitlab_encodes_the_project_and_fetches_each_diff() -> None:
    commits = fixture("gitlab-com-commits.json")
    seen: list[httpx.Request] = []
    http = mock(
        {
            "/repository/commits": commits,
            "/diff": fixture("gitlab-com-diff.json"),
            "/releases": fixture("gitlab-com-releases.json"),
        },
        seen,
    )
    ref = RepoRef("gitlab-org/gitlab-runner", "executors/docker")
    host = CodeHost("gitlab", "https://gitlab.com", "glpat", {"runner": ref})
    newest = code._time(commits[0]["committed_date"])
    assert newest is not None
    res = code.code_changes(http, host, "runner", 168, now=newest + dt.timedelta(hours=1))
    assert seen[0].url.raw_path.startswith(b"/api/v4/projects/gitlab-org%2Fgitlab-runner/repository/commits?")
    assert seen[0].headers["PRIVATE-TOKEN"] == "glpat"
    assert "5a79d54 Daniel Keenan: Apply allowed_users to Docker service containers" in res.text
    assert "files: executors/docker/docker.go, executors/docker/services_test.go" in res.text


GITHUB_COMMITS = [  # shape from GitHub's REST docs ("List commits")
    {
        "sha": "6dcb09b5b57875f334f61aebed695e2e4193db5e",
        "commit": {
            "author": {"name": "Monalisa Octocat", "date": "2026-11-24T10:00:00Z"},
            "committer": {"name": "GitHub", "date": "2026-11-24T10:01:00Z"},
            "message": "Fix all the bugs\n\nlong body",
        },
        "author": {"login": "octocat"},
    }
]
GITHUB_COMMIT = {"sha": GITHUB_COMMITS[0]["sha"], "files": [{"filename": f"f{i}.go"} for i in range(7)]}
GITHUB_RELEASES = [{"tag_name": "v1.0.0", "name": "v1.0.0", "published_at": "2026-11-24T09:00:00Z"}]


def test_github_uses_login_bearer_token_and_caps_the_file_list() -> None:
    seen: list[httpx.Request] = []
    http = mock(
        {"/commits": GITHUB_COMMITS, GITHUB_COMMIT["sha"]: GITHUB_COMMIT, "/releases": GITHUB_RELEASES}, seen
    )
    host = CodeHost("github", "https://api.github.com", "ghp", {"api": RepoRef("acme/api")})
    res = code.code_changes(http, host, "api", 24, now=dt.datetime(2026, 11, 24, 12, tzinfo=dt.UTC))
    assert "2026-11-24 10:01Z 6dcb09b octocat: Fix all the bugs" in res.text
    assert "files: f0.go, f1.go, f2.go, f3.go, f4.go (+2 more)" in res.text
    assert "2026-11-24 09:00Z v1.0.0 v1.0.0" in res.text
    assert seen[0].headers["Authorization"] == "Bearer ghp"
    assert "sha" not in seen[0].url.params  # no branch configured: the default branch


def test_window_limits_and_honest_counts() -> None:
    now = dt.datetime(2026, 11, 24, 12, tzinfo=dt.UTC)
    many = [
        {
            "id": f"{i:040x}",
            "committed_date": (now - dt.timedelta(minutes=i)).isoformat(),
            "author_name": "a",
            "title": "x" * 300,
        }
        for i in range(30)
    ]
    http = mock({"/repository/commits": many, "/diff": [], "/releases": []}, [])
    host = CodeHost("gitlab", "https://gl", None, {"svc": RepoRef("g/p")})
    text = code.code_changes(http, host, "svc", 1, now=now).text
    assert "30 or more commits, newest first; showing 20, shorten the window for the rest:" in text
    assert "(changed files are listed for the 10 newest commits)" in text
    assert max(len(line) for line in text.splitlines()) < 200  # titles are capped
    for bad in (0, 169, "24", True):
        with pytest.raises(ToolError, match="hours"):
            code.code_changes(http, host, "svc", bad)  # type: ignore[arg-type]
    with pytest.raises(ToolError, match="configured: svc"):
        code.code_changes(http, host, "other")


@pytest.mark.parametrize(
    ("status", "message"), [(401, "token's read access"), (403, "token's read access"), (404, "not found")]
)
def test_host_errors_become_plain_messages(status: int, message: str) -> None:
    http = mock({"/commits": status}, [])
    host = CodeHost("gitea", "http://g", None, {"svc": RepoRef("a/b")})
    tool = code.make_tools(http, host)[0]
    res = tool(service="svc")
    assert not res.ok and message in res.text


def test_config_validates_repos_paths_and_providers() -> None:
    cfg = parse(
        {
            "sources": {
                "code": {
                    "provider": "gitlab",
                    "token_env": "T",
                    "services": {
                        "api": "grp/sub/api",
                        "web": {"repo": "grp/web", "path": "apps/web", "branch": "main"},
                    },
                }
            }
        },
        env={"T": "glpat"},
    )
    host = cfg.sources.code
    assert (
        host is not None and host.url == "https://gitlab.com" and host.headers() == {"PRIVATE-TOKEN": "glpat"}
    )
    assert host.services["web"] == RepoRef("grp/web", "apps/web", "main")
    for bad, match in (
        ({"provider": "svn", "services": {"a": "b/c"}}, "provider"),
        ({"provider": "gitea", "services": {"a": "b/c"}}, "url is required"),
        ({"provider": "github", "services": {}}, "at least one"),
        ({"provider": "github", "services": {"a": "no-slash"}}, "owner/name"),
        ({"provider": "github", "services": {"a": "../etc/passwd"}}, "owner/name"),
        ({"provider": "github", "services": {"a": {"repo": "b/c", "path": "../x"}}}, "plain path"),
        ({"provider": "github", "services": {"a": {"repo": "b/c", "branch": "x;rm"}}}, "plain path"),
        ({"provider": "github", "services": {"Bad Name": "b/c"}}, "service names"),
    ):
        with pytest.raises(ConfigError, match=match):
            parse({"sources": {"code": bad}}, env={})


def test_offered_only_when_configured_reviewed_and_named_in_the_prompt() -> None:
    assert CODE_TOOLS <= READ_ONLY_TOOLS
    assert not {t.name for t in build_tools_for(parse({}, env={}))} & CODE_TOOLS
    cfg = parse({"sources": {"code": {"provider": "github", "services": {"api": "acme/api"}}}}, env={})
    [tool] = build_tools_for(cfg)
    assert tool.name == "code_changes" and tool.input_schema["properties"]["service"]["enum"] == ["api"]
    assert "code changes (commits with changed files, releases)" in prompts.system_prompt(cfg)

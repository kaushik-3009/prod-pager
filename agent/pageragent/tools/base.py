"""Tool interface and the helpers the read-only tools share (DESIGN I1, §7).

A tool returns a ToolResult: `raw` is kept in the transcript for audit, `text`
is what the model sees, capped at MAX_TEXT_CHARS. Tools raise ToolError for bad
input or a failed backend; Tool.__call__ turns that, and any other exception,
into ToolResult(ok=False) so the model can say what it could not see.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

MAX_TEXT_CHARS = 6000
HTTP_TIMEOUT_S = 10.0
SERVICE_RE = re.compile(r"[a-z0-9-]+")


class ToolError(Exception):
    """Invalid input or a backend failure; its message is shown to the model as is."""


@dataclass
class ToolResult:
    text: str
    ok: bool = True
    raw: Any = None
    truncated: bool = False


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_schema: dict[str, Any]  # JSON schema of the input object
    fn: Callable[..., ToolResult]

    def __call__(self, **kwargs: Any) -> ToolResult:
        try:
            res = self.fn(**kwargs)
        except ToolError as e:
            return ToolResult(text=str(e), ok=False)
        except Exception as e:  # noqa: BLE001 - surface every backend failure to the model
            return ToolResult(text=f"{self.name} failed: {type(e).__name__}: {e}", ok=False)
        if len(res.text) > MAX_TEXT_CHARS:
            res.text = res.text[: MAX_TEXT_CHARS - 40] + "\n...[truncated by tool budget]"
            res.truncated = True
        return res


@dataclass
class Endpoints:
    prometheus: str = "http://127.0.0.1:9090"
    loki: str = "http://127.0.0.1:3100"
    tempo: str = "http://127.0.0.1:3200"
    runbooks_dir: str = "runbooks"
    compose_project: str = "pager"


def check_service(service: Any) -> str:
    if not isinstance(service, str) or not SERVICE_RE.fullmatch(service):
        raise ToolError(f"invalid service {service!r}: use lowercase letters, digits and dashes only")
    return service


def get_json(http: httpx.Client, url: str, params: dict[str, str]) -> Any:
    try:
        resp = http.get(url, params=params, timeout=HTTP_TIMEOUT_S)
    except httpx.HTTPError as e:
        raise ToolError(f"{url} unreachable: {type(e).__name__}: {e}") from e
    if resp.status_code >= 400:
        raise ToolError(f"HTTP {resp.status_code} from {url}: {resp.text[:300]}")
    return resp.json()


def prometheus(http: httpx.Client, base: str, path: str, params: dict[str, str]) -> dict[str, Any]:
    """GET a Prometheus API path and return the body, raising ToolError unless status is success."""
    body = get_json(http, base.rstrip("/") + path, params)
    if not isinstance(body, dict) or body.get("status") != "success":
        kind = body.get("errorType", "") if isinstance(body, dict) else ""
        err = body.get("error", body) if isinstance(body, dict) else body
        raise ToolError(f"prometheus error {kind}: {err}")
    return body

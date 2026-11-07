"""Tool interface. Every tool is read-only (DESIGN I1).

A tool returns a ToolResult: `raw` is kept in the transcript for audit, `text`
is what the model sees. Tools enforce their own output budget: `text` must stay
under MAX_TEXT_CHARS, summarizing when the raw data is larger (DESIGN §7).
Backend failures are returned as ToolResult(ok=False, text=<what failed>), never
raised, so the model can say what it could not see.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

MAX_TEXT_CHARS = 6000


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
    # JSON schema for the input object (Anthropic tool-use `input_schema`).
    input_schema: dict[str, Any]
    fn: Callable[..., ToolResult]
    read_only: bool = True

    def __call__(self, **kwargs: Any) -> ToolResult:
        try:
            res = self.fn(**kwargs)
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
    pg_dsn: str = "postgresql://shop:shop@127.0.0.1:5432/shop"
    runbooks_dir: str = "runbooks"
    compose_project: str = "pager"
    extra: dict[str, str] = field(default_factory=dict)

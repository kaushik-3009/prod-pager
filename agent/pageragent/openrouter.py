"""OpenRouter backend (OpenAI-compatible chat completions with tool calls).

The agent loop speaks Anthropic-style blocks (text / tool_use / tool_result) so
transcripts replay identically across backends. This module translates at the
edge: Anthropic-style messages out, OpenAI-style responses back in.

Routing (ADR-0008): model `z-ai/glm-5.3-flash`, provider order Relace then Morph,
`allow_fallbacks: false` so a request never silently lands on a third provider
with a different quantization. The provider that actually answered is recorded
in every response (`provider`), because Relace serves fp4 and Morph fp8 and the
difference matters when comparing scores.

`create` makes exactly one HTTP request and never retries: the graph's call is
the unit of budgeting and billing, so a failure surfaces as ModelError.
"""

from __future__ import annotations

import json
import os
from typing import Any

import httpx

from .llm import DEFAULT_MAX_TOKENS, ModelError

DEFAULT_OPENROUTER_MODEL = "z-ai/glm-5.3-flash"
DEFAULT_PROVIDERS = ("relace", "morph")  # primary, backup
BASE_URL = "https://openrouter.ai/api/v1"
KEY_ENV = "OPENROUTER_API_KEY"

_FINISH_TO_STOP = {"tool_calls": "tool_use", "stop": "end_turn", "length": "max_tokens"}


def to_openai_messages(system: str, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Anthropic-style conversation -> OpenAI chat messages."""
    out: list[dict[str, Any]] = [{"role": "system", "content": system}]
    for m in messages:
        content = m["content"]
        blocks = content if isinstance(content, list) else [{"type": "text", "text": content}]
        if m["role"] == "assistant":
            text = "".join(b["text"] for b in blocks if b.get("type") == "text")
            calls = [
                {
                    "id": b["id"],
                    "type": "function",
                    "function": {"name": b["name"], "arguments": json.dumps(b.get("input") or {})},
                }
                for b in blocks
                if b.get("type") == "tool_use"
            ]
            # null content is only valid alongside tool_calls
            msg: dict[str, Any] = {"role": "assistant", "content": text or (None if calls else "")}
            if calls:
                msg["tool_calls"] = calls
            out.append(msg)
            continue
        # user turn: tool results must directly follow the assistant tool_calls
        for b in blocks:
            if b.get("type") == "tool_result":
                body = b.get("content", "")
                body = body if isinstance(body, str) else json.dumps(body)
                if b.get("is_error"):
                    body = f"ERROR: {body}"
                out.append({"role": "tool", "tool_call_id": b["tool_use_id"], "content": body})
        text = "\n\n".join(b["text"] for b in blocks if b.get("type") == "text")
        if text:
            out.append({"role": "user", "content": text})
    return out


def to_openai_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {"name": t["name"], "description": t["description"], "parameters": t["input_schema"]},
        }
        for t in tools
    ]


def from_openai_response(data: dict[str, Any]) -> dict[str, Any]:
    """OpenAI-style completion -> the response dict shape graph.py expects.

    Raises ModelError (never KeyError/ValueError) when the body is not a completion.
    """
    try:
        return _translate(data)
    except (KeyError, IndexError, TypeError, ValueError, AttributeError) as e:
        raise ModelError(f"unexpected response shape: {str(data)[:300]}") from e


def _translate(data: dict[str, Any]) -> dict[str, Any]:
    choice = data["choices"][0]
    msg = choice["message"]
    content: list[dict[str, Any]] = []
    if msg.get("reasoning"):
        # Recorded for the transcript only; never sent back to the model.
        content.append({"type": "thinking", "thinking": str(msg["reasoning"]), "signature": ""})
    if msg.get("content"):
        content.append({"type": "text", "text": msg["content"]})
    for tc in msg.get("tool_calls") or []:
        raw = tc["function"].get("arguments") or "{}"
        try:
            args = json.loads(raw)
            if not isinstance(args, dict):
                raise ValueError("arguments is not an object")
        except ValueError:
            # Surface it: the tool node reports the bad input back to the model.
            args = {"_unparseable_arguments": str(raw)[:500]}
        content.append({"type": "tool_use", "id": tc["id"], "name": tc["function"]["name"], "input": args})
    u = data.get("usage") or {}
    cached = int((u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
    prompt = int(u.get("prompt_tokens") or 0)
    usage: dict[str, Any] = {
        "input_tokens": max(prompt - cached, 0),  # Anthropic convention: excludes cache reads
        "output_tokens": int(u.get("completion_tokens") or 0),
        "cache_read_input_tokens": cached,
        "cache_creation_input_tokens": 0,
    }
    if u.get("cost") is not None:
        usage["cost_usd"] = float(u["cost"])
    finish = choice.get("finish_reason")
    return {
        "content": content,
        "stop_reason": _FINISH_TO_STOP.get(finish, finish),
        "model": data.get("model"),
        "provider": data.get("provider"),
        "usage": usage,
    }


class OpenRouterModel:
    def __init__(
        self,
        model: str = DEFAULT_OPENROUTER_MODEL,
        effort: str = "medium",
        providers: tuple[str, ...] = DEFAULT_PROVIDERS,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        *,
        api_key: str | None = None,
        http: httpx.Client | None = None,
        allow_provider_fallbacks: bool = False,
    ) -> None:
        key = api_key or os.environ.get(KEY_ENV)
        if not key:
            raise ModelError(f"{KEY_ENV} is not set")
        self.name, self.effort, self.providers, self.max_tokens = model, effort, providers, max_tokens
        self.allow_provider_fallbacks = allow_provider_fallbacks
        self.base_url = BASE_URL
        self.http = http or httpx.Client(timeout=180)
        self._headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "X-Title": "Pager",
        }

    def request_body(
        self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> dict[str, Any]:
        provider: dict[str, Any] = {
            "order": list(self.providers),
            "allow_fallbacks": self.allow_provider_fallbacks,
            "require_parameters": True,
        }
        if self.allow_provider_fallbacks:
            provider["only"] = list(self.providers)
        return {
            "model": self.name,
            "messages": to_openai_messages(system, messages),
            "tools": to_openai_tools(tools),
            "max_tokens": self.max_tokens,
            "reasoning": {"effort": self.effort},
            "usage": {"include": True},
            "provider": provider,
        }

    def request_bytes(self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> int:
        """Bytes of the JSON body `create` would POST (thinking blocks are not sent back)."""
        return len(json.dumps(self.request_body(system, messages, tools), ensure_ascii=True).encode())

    def create(
        self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> dict[str, Any]:
        body = self.request_body(system, messages, tools)
        try:
            r = self.http.post(f"{self.base_url}/chat/completions", headers=self._headers, json=body)
        except httpx.TransportError as e:
            raise ModelError(f"transport error: {e}") from e
        if r.status_code != 200:
            raise ModelError(f"HTTP {r.status_code}: {r.text[:300]}", status_code=r.status_code)
        try:
            data = r.json()
        except ValueError as e:
            raise ModelError("HTTP 200 response body is not valid JSON") from e
        if not isinstance(data, dict):
            raise ModelError(f"unexpected response shape: {str(data)[:300]}")
        if "error" in data:  # OpenRouter can return 200 with an error body
            error = data["error"]
            code = error.get("code") if isinstance(error, dict) else None
            status = code if isinstance(code, int) and not isinstance(code, bool) else None
            usage = data.get("usage")
            cost = usage.get("cost") if isinstance(usage, dict) else None
            raise ModelError(f"error body: {str(error)[:300]}", status_code=status, cost_usd=cost or 0.0)
        return from_openai_response(data)


class OpenAICompatModel(OpenRouterModel):
    """Any OpenAI-compatible chat completions API: Ollama, vLLM, LM Studio, OpenAI.

    Sends only standard fields (no OpenRouter provider routing, reasoning or usage
    options). The API key is optional; local servers usually need none. Servers that
    do not report a cost leave the run's cost unknown, so a cost cap cannot apply.
    """

    def __init__(
        self,
        model: str,
        base_url: str,
        *,
        api_key: str | None = None,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        http: httpx.Client | None = None,
        timeout_s: float = 180.0,
    ) -> None:
        # local CPU inference can take minutes per request: the timeout is configurable (model.timeout_s)
        super().__init__(
            model,
            providers=(),
            max_tokens=max_tokens,
            api_key=api_key or "none",
            http=http or httpx.Client(timeout=timeout_s),
        )
        self.base_url = base_url.rstrip("/")
        if not api_key:
            self._headers.pop("Authorization", None)

    def request_body(
        self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> dict[str, Any]:
        return {
            "model": self.name,
            "messages": to_openai_messages(system, messages),
            "tools": to_openai_tools(tools),
            "max_tokens": self.max_tokens,
        }

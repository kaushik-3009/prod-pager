"""Model clients. Responses are plain dicts so they checkpoint and replay as JSON.

A response dict has: content (list of block dicts, passed back to the API
unchanged, thinking blocks included), stop_reason, model, usage.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Protocol

DEFAULT_MODEL = "claude-opus-5-5"


class ModelClient(Protocol):
    name: str

    def create(
        self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> dict[str, Any]: ...


class AnthropicModel:
    """Claude via the Messages API.

    Server-side refusal fallback is on (`fallbacks: "default"`); the transcript
    records `model` per call so a fallback turn is visible in scoring.
    """

    def __init__(self, model: str = DEFAULT_MODEL, effort: str = "medium", max_tokens: int = 16000) -> None:
        import anthropic  # deferred: replay tests must not need credentials

        self.name, self.effort, self.max_tokens = model, effort, max_tokens
        self.client = anthropic.Anthropic(max_retries=0)

    def create(
        self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> dict[str, Any]:
        resp = self.client.beta.messages.create(  # type: ignore[call-overload]
            model=self.name,
            max_tokens=self.max_tokens,
            system=system,
            messages=messages,
            tools=tools,
            output_config={"effort": self.effort},
            cache_control={"type": "ephemeral"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        d: dict[str, Any] = resp.to_dict()
        return d


BACKENDS = ("anthropic", "openrouter")


def make_model(
    backend: str = "anthropic",
    model: str | None = None,
    effort: str = "medium",
    providers: tuple[str, ...] | None = None,
    *,
    allow_provider_fallbacks: bool = False,
) -> ModelClient:
    """Build a live model client. Imports are deferred so offline runs need no credentials."""
    if backend == "anthropic":
        return AnthropicModel(model or DEFAULT_MODEL, effort=effort)
    if backend == "openrouter":
        from .openrouter import DEFAULT_OPENROUTER_MODEL, DEFAULT_PROVIDERS, OpenRouterModel

        return OpenRouterModel(
            model or DEFAULT_OPENROUTER_MODEL,
            effort=effort,
            providers=providers or DEFAULT_PROVIDERS,
            allow_provider_fallbacks=allow_provider_fallbacks,
        )
    raise ValueError(f"unknown backend {backend!r}; want one of {BACKENDS}")


class ScriptedModel:
    """Replays recorded responses in order. Used by replay tests and offline runs."""

    def __init__(self, responses: Sequence[dict[str, Any]], name: str = "scripted") -> None:
        self.name, self.responses, self.calls = name, list(responses), 0
        self.seen: list[list[dict[str, Any]]] = []

    @classmethod
    def from_transcript(cls, path: str | Path) -> ScriptedModel:
        """Load every recorded `llm` event from a transcript.jsonl."""
        out = []
        for line in Path(path).read_text().splitlines():
            ev = json.loads(line)
            if ev.get("kind") == "llm":
                out.append(ev["response"])
        return cls(out, name="replay")

    def create(
        self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> dict[str, Any]:
        if self.calls >= len(self.responses):
            raise RuntimeError(f"scripted model exhausted after {self.calls} calls")
        self.seen.append(list(messages))  # snapshot: callers may append afterwards
        r = self.responses[self.calls]
        self.calls += 1
        return r

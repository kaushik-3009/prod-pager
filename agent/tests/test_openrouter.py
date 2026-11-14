"""OpenRouter backend tests. Transport is mocked: nothing here touches the network
and none of it proves the live API behaves this way (see docs/handoff.md)."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from pageragent.llm import make_model
from pageragent.openrouter import (
    DEFAULT_OPENROUTER_MODEL,
    DEFAULT_PROVIDERS,
    OpenRouterError,
    OpenRouterModel,
    from_openai_response,
    to_openai_messages,
)

TOOLS = [{"name": "promql_instant", "description": "d", "input_schema": {"type": "object", "properties": {}}}]
CONVO: list[dict[str, Any]] = [
    {"role": "user", "content": "alerts: ..."},
    {
        "role": "assistant",
        "content": [
            {"type": "text", "text": "checking"},
            {"type": "tool_use", "id": "c1", "name": "promql_instant", "input": {"q": "up"}},
        ],
    },
    {
        "role": "user",
        "content": [
            {"type": "tool_result", "tool_use_id": "c1", "content": "[E1] up=1"},
            {"type": "text", "text": "budget note"},
        ],
    },
]


def completion(**over: Any) -> dict[str, Any]:
    call = {"id": "c2", "type": "function", "function": {"name": "promql_instant", "arguments": '{"q":"x"}'}}
    base: dict[str, Any] = {
        "model": "z-ai/glm-5.3-flash",
        "provider": "Relace",
        "choices": [
            {
                "finish_reason": "tool_calls",
                "message": {"content": None, "reasoning": "think", "tool_calls": [call]},
            }
        ],
        "usage": {
            "prompt_tokens": 1000,
            "completion_tokens": 50,
            "prompt_tokens_details": {"cached_tokens": 400},
            "cost": 0.0002,
        },
    }
    base.update(over)
    return base


def model(handler: Any, **kw: Any) -> OpenRouterModel:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return OpenRouterModel(api_key="k", http=client, backoff_s=0, **kw)


def test_messages_translate_tool_results_follow_calls() -> None:
    out = to_openai_messages("SYS", CONVO)
    assert [m["role"] for m in out] == ["system", "user", "assistant", "tool", "user"]
    assert out[2]["tool_calls"][0]["function"] == {"name": "promql_instant", "arguments": '{"q": "up"}'}
    assert out[3] == {"role": "tool", "tool_call_id": "c1", "content": "[E1] up=1"}
    assert out[4]["content"] == "budget note"


def test_error_tool_result_is_marked() -> None:
    msgs = [
        {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": "c", "is_error": True, "content": "boom"}],
        }
    ]
    assert to_openai_messages("S", msgs)[1]["content"] == "ERROR: boom"


def test_response_translation_usage_and_provider() -> None:
    r = from_openai_response(completion())
    assert r["stop_reason"] == "tool_use" and r["provider"] == "Relace"
    assert r["usage"] == {
        "input_tokens": 600,
        "output_tokens": 50,
        "cache_read_input_tokens": 400,
        "cache_creation_input_tokens": 0,
        "cost_usd": 0.0002,
    }
    assert [b["type"] for b in r["content"]] == ["thinking", "tool_use"]
    assert r["content"][1]["input"] == {"q": "x"}


def test_unparseable_arguments_are_surfaced_not_crashed() -> None:
    d = completion()
    d["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"] = "{bad"
    assert "_unparseable_arguments" in from_openai_response(d)["content"][-1]["input"]


def test_request_pins_provider_order_without_fallback() -> None:
    seen: dict[str, Any] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["body"], seen["auth"] = json.loads(req.content), req.headers["authorization"]
        return httpx.Response(200, json=completion())

    model(handler).create("S", CONVO, TOOLS)
    b = seen["body"]
    assert b["model"] == DEFAULT_OPENROUTER_MODEL == "z-ai/glm-5.3-flash"
    assert b["provider"] == {
        "order": ["relace", "morph"],
        "allow_fallbacks": False,
        "require_parameters": True,
    }
    assert tuple(b["provider"]["order"]) == DEFAULT_PROVIDERS
    assert b["tools"][0]["function"]["name"] == "promql_instant" and seen["auth"] == "Bearer k"


def test_retries_then_succeeds_and_gives_up() -> None:
    calls = {"n": 0}

    def flaky(_: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return (
            httpx.Response(429, text="slow down")
            if calls["n"] < 3
            else httpx.Response(200, json=completion())
        )

    response = model(flaky).create("S", CONVO, TOOLS)
    assert response["usage"]["output_tokens"] == 50
    assert response["request_attempts"] == 3
    assert calls["n"] == 3
    with pytest.raises(OpenRouterError, match="gave up"):
        model(lambda _: httpx.Response(503, text="down")).create("S", CONVO, TOOLS)


def test_explicit_fallback_restricts_providers() -> None:
    client = model(lambda _: httpx.Response(200, json=completion()))
    client.providers = ("darkbloom", "xiaomi", "deepinfra")
    client.allow_provider_fallbacks = True
    routing = client.request_body("S", CONVO, TOOLS)["provider"]
    assert routing == {
        "order": ["darkbloom", "xiaomi", "deepinfra"],
        "only": ["darkbloom", "xiaomi", "deepinfra"],
        "allow_fallbacks": True,
        "require_parameters": True,
    }


def test_client_errors_and_error_bodies() -> None:
    with pytest.raises(OpenRouterError, match="HTTP 401"):
        model(lambda _: httpx.Response(401, text="bad key")).create("S", CONVO, TOOLS)
    with pytest.raises(OpenRouterError, match="gave up"):
        model(lambda _: httpx.Response(200, json={"error": {"message": "no provider"}})).create(
            "S", CONVO, TOOLS
        )


def test_malformed_json_retries_and_exhausts_with_backend_error() -> None:
    calls = 0

    def malformed_then_valid(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, text="not JSON") if calls == 1 else httpx.Response(200, json=completion())

    response = model(malformed_then_valid).create("S", CONVO, TOOLS)
    assert response["provider"] == "Relace"
    assert response["request_attempts"] == 2
    assert calls == 2

    calls = 0

    def always_malformed(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, text="not JSON")

    with pytest.raises(OpenRouterError, match="HTTP 200 response body is not valid JSON"):
        model(always_malformed, max_attempts=3).create("S", CONVO, TOOLS)
    assert calls == 3


def test_missing_key_and_factory(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(OpenRouterError, match="OPENROUTER_API_KEY"):
        make_model("openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    assert make_model("openrouter").name == "z-ai/glm-5.3-flash"
    with pytest.raises(ValueError):
        make_model("nope")


def test_exhausted_rate_limit_exposes_structured_status() -> None:
    with pytest.raises(OpenRouterError) as exc:
        model(lambda _: httpx.Response(429, text="limited"), max_attempts=1).create("S", CONVO, TOOLS)
    assert exc.value.status_code == 429
    with pytest.raises(OpenRouterError) as exc:
        model(lambda _: httpx.Response(503, text="429 in unrelated text"), max_attempts=1).create(
            "S", CONVO, TOOLS
        )
    assert exc.value.status_code == 503
    with pytest.raises(OpenRouterError) as exc:
        model(lambda _: httpx.Response(200, json={"error": {"code": 429}}), max_attempts=1).create(
            "S", CONVO, TOOLS
        )
    assert exc.value.status_code == 429

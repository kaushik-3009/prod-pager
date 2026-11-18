"""OpenRouter backend tests. Transport is mocked; nothing here touches the network."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from pageragent import ModelError, make_model
from pageragent.openrouter import (
    DEFAULT_OPENROUTER_MODEL,
    DEFAULT_PROVIDERS,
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
    return OpenRouterModel(api_key="k", http=client, **kw)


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


@pytest.mark.parametrize(
    "body",
    [
        {"choices": [{"message": {"tool_calls": [{"id": "c"}]}}]},  # no function
        {"choices": [{"message": {"tool_calls": [{"function": {"name": "n"}}]}}]},  # no id
        {"choices": [{"message": {"content": "x"}}], "usage": {"prompt_tokens": "many"}},
        {"choices": [{"message": "not an object"}]},
        [],
    ],
)
def test_malformed_completion_raises_model_error(body: Any) -> None:
    with pytest.raises(ModelError, match="unexpected response shape") as exc:
        model(lambda _: httpx.Response(200, json=body)).create("S", CONVO, TOOLS)
    assert exc.value.status_code is None


def test_error_body_carries_reported_cost() -> None:
    reply = httpx.Response(200, json={"error": {"code": 502}, "usage": {"cost": 0.004}})
    with pytest.raises(ModelError) as exc:
        model(lambda _: reply).create("S", CONVO, TOOLS)
    assert exc.value.status_code == 502 and exc.value.cost_usd == 0.004


def test_empty_assistant_turn_sends_empty_string_not_null() -> None:
    thinking_only = {"role": "assistant", "content": [{"type": "thinking", "thinking": "t"}]}
    assert to_openai_messages("S", [thinking_only])[-1] == {"role": "assistant", "content": ""}
    call_only = {"role": "assistant", "content": CONVO[1]["content"][1:]}
    with_call = to_openai_messages("S", [CONVO[0], call_only])
    assert with_call[-1]["content"] is None and with_call[-1]["tool_calls"]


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


def test_one_request_per_call_and_no_retry() -> None:
    calls = 0

    def limited(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(429, text="slow down")

    with pytest.raises(ModelError, match="HTTP 429") as exc:
        model(limited).create("S", CONVO, TOOLS)
    assert calls == 1 and exc.value.status_code == 429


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


@pytest.mark.parametrize(
    "reply,match,status",
    [
        (httpx.Response(401, text="bad key"), "HTTP 401", 401),
        (httpx.Response(503, text="429 in unrelated text"), "HTTP 503", 503),
        (httpx.Response(200, text="not JSON"), "not valid JSON", None),
        (httpx.Response(200, json={"error": {"message": "no provider"}}), "error body", None),
        (httpx.Response(200, json={"error": {"code": 429}}), "error body", 429),
    ],
)
def test_failures_raise_model_error_with_status(
    reply: httpx.Response, match: str, status: int | None
) -> None:
    with pytest.raises(ModelError, match=match) as exc:
        model(lambda _: reply).create("S", CONVO, TOOLS)
    assert exc.value.status_code == status


def test_missing_key_and_factory(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(ModelError, match="OPENROUTER_API_KEY"):
        make_model("openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    built = make_model("openrouter", max_tokens=4096)
    assert built.name == "z-ai/glm-5.3-flash" and getattr(built, "max_tokens", None) == 4096
    with pytest.raises(ValueError):
        make_model("nope")


def test_request_bytes_measures_the_sent_body_without_thinking() -> None:
    m = model(lambda req: httpx.Response(500))
    thinking = {"type": "thinking", "thinking": "z" * 5000, "signature": ""}
    call = {"type": "tool_use", "id": "t1", "name": "x", "input": {}}
    plain = [{"role": "user", "content": "alert"}, {"role": "assistant", "content": [call]}]
    with_thinking = [plain[0], {"role": "assistant", "content": [thinking, call]}]
    size = m.request_bytes("sys", with_thinking, [])
    assert size == m.request_bytes("sys", plain, [])
    assert size == len(json.dumps(m.request_body("sys", plain, []), ensure_ascii=True).encode())

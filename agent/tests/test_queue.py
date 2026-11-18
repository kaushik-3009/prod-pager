"""queue_inspect: parsing, ordering, and the read-only guards (DESIGN I1)."""

from __future__ import annotations

from typing import Any

import pytest

from pageragent.tools import queue
from pageragent.tools.base import ToolError

STREAM = ["length", 120, "last-generated-id", "1700000000300-0", "groups", 1]
GROUPS = [["name", "workers", "consumers", 1, "pending", 3, "last-delivered-id", "1700000000300-0", "lag", 0]]
PENDING = [
    ["1700000000100-0", "worker-a", 2000, 1],
    ["1700000000050-0", "worker-a", 61000, 9],  # the poison message: delivered again and again
    ["1700000000200-0", "worker-a", 1500, 1],
]
ENTRIES = {
    "1700000000050-0": [
        [
            "1700000000050-0",
            ["type", "order.placed", "order_id", "0", "items", "[]", "source", "legacy-importer"],
        ]
    ],
    "1700000000100-0": [["1700000000100-0", ["type", "order.placed", "order_id", "41"]]],
    "1700000000200-0": [],
}


def fake(log: list[tuple[Any, ...]]) -> queue.Execute:
    def execute(*args: Any) -> Any:
        log.append(args)
        if args[:2] == ("XINFO", "STREAM"):
            return STREAM
        if args[:2] == ("XINFO", "GROUPS"):
            return GROUPS
        if args[0] == "XPENDING":
            return PENDING
        if args[0] == "XRANGE":
            return ENTRIES[args[2]]
        raise AssertionError(args)

    return queue.guarded(execute)


def tool(log: list[tuple[Any, ...]]) -> Any:
    return queue.make_tools(lambda: fake(log))[0]


def test_most_redelivered_entry_comes_first_with_its_fields() -> None:
    log: list[tuple[Any, ...]] = []
    res = tool(log)()
    assert res.ok, res.text
    lines = res.text.splitlines()
    assert lines[0] == "stream order-events: 120 entries, last id 1700000000300-0"
    assert "group workers: consumers 1, pending 3, lag 0" in lines[1]
    first = next(line for line in lines if "deliveries=" in line)
    assert "1700000000050-0" in first and "deliveries=9" in first and "idle=61.0s" in first
    assert "1700000000050-0: type=order.placed order_id=0 items=[] source=legacy-importer" in res.text
    assert "1700000000200-0: (entry deleted)" in res.text
    assert {a[0] for a in log} <= queue.READ_COMMANDS


def test_guard_refuses_writes_before_the_network() -> None:
    sent: list[tuple[Any, ...]] = []
    call = queue.guarded(lambda *a: sent.append(a))
    for cmd in ("XADD", "XACK", "XDEL", "DEL", "FLUSHALL", "xclaim", "CONFIG", ""):
        with pytest.raises(ToolError):
            call(cmd, "order-events")
    assert sent == []
    call("xinfo", "STREAM", "order-events")  # case-insensitive allow
    assert sent == [("xinfo", "STREAM", "order-events")]


def test_agent_redis_user_is_the_read_only_one() -> None:
    assert queue.AGENT_REDIS_URL.startswith("redis://pager_ro:")


@pytest.mark.parametrize("stream", ["", "a b", "x" * 65, "order-events;DEL"])
def test_bad_stream_names_are_rejected(stream: str) -> None:
    res = tool([])(stream=stream)
    assert not res.ok and "invalid stream" in res.text


def test_redis_errors_become_tool_errors() -> None:
    import redis

    def broken() -> queue.Execute:
        def execute(*args: Any) -> Any:
            raise redis.ConnectionError("refused")

        return execute

    res = queue.make_tools(broken)[0]()
    assert not res.ok and "redis unreachable" in res.text


def test_map_replies_parse_like_flat_ones() -> None:
    # RESP3 servers answer XINFO with maps; the tool must read either shape.
    log: list[tuple[Any, ...]] = []
    flat = fake(log)

    def as_maps(*args: Any) -> Any:
        out = flat(*args)
        if args[0] == "XINFO":
            return queue._pairs(out) if args[1] == "STREAM" else [queue._pairs(g) for g in out]
        return out

    res = queue.make_tools(lambda: as_maps)[0]()
    assert "group workers: consumers 1, pending 3" in res.text and "deliveries=9" in res.text

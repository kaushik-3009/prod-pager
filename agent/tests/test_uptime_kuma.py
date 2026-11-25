"""Uptime Kuma webhook input. The fixtures are real bodies captured from Uptime Kuma 1.23.16 (E30)."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from pageragent import alerts

FIX = Path(__file__).parent / "fixtures"


def load(name: str) -> dict[str, Any]:
    return json.loads((FIX / f"uptime-kuma-1.23.16-{name}.json").read_text())


def test_a_down_heartbeat_becomes_one_firing_alert() -> None:
    [a] = alerts.from_uptime_kuma(load("down"))
    assert a["labels"]["alertname"] == "MonitorDown"
    assert a["labels"]["service"] == "checkout-api"  # no service tag: the monitor name
    assert a["labels"]["target"] == "http://127.0.0.1:8902/health"
    assert a["labels"]["source"] == "uptime_kuma"
    assert a["annotations"]["summary"] == "Request failed with status code 500"
    assert a["annotations"]["description"] == "Checkout HTTP health"
    assert a["startsAt"] == "2026-11-24T22:46:14.374+00:00"


def test_up_pending_maintenance_and_the_test_button_are_not_investigated() -> None:
    assert alerts.from_uptime_kuma(load("up")) == []
    for status in (2, 3):  # PENDING, MAINTENANCE
        body = load("down")
        body["heartbeat"]["status"] = status
        assert alerts.from_uptime_kuma(body) == []
    assert alerts.from_uptime_kuma({"heartbeat": None, "monitor": None, "msg": "Uptime Kuma testing"}) == []


def test_a_service_tag_names_the_service_and_tags_become_labels() -> None:
    body = load("down")
    body["monitor"]["tags"] = [
        {"name": "service", "value": "checkout"},
        {"name": "env", "value": "prod"},
    ]
    [a] = alerts.from_uptime_kuma(body)
    assert a["labels"]["service"] == "checkout"
    assert a["labels"]["env"] == "prod"


def test_credentials_and_query_strings_never_reach_the_model() -> None:
    body = load("down")
    body["monitor"]["url"] = "https://probe:hunter2@api.example.com:8443/health?apikey=abc123#x"
    [a] = alerts.from_uptime_kuma(body)
    assert a["labels"]["target"] == "https://api.example.com:8443/health"
    assert "hunter2" not in json.dumps(a) and "abc123" not in json.dumps(a)


def test_host_monitors_use_hostname_and_port() -> None:
    body = load("down")
    body["monitor"].update({"type": "port", "url": "https://", "hostname": "db.internal", "port": 5432})
    [a] = alerts.from_uptime_kuma(body)
    assert a["labels"]["target"] == "db.internal:5432"
    assert a["labels"]["monitor_type"] == "port"


def test_other_payloads_are_rejected() -> None:
    with pytest.raises(alerts.AlertError):
        alerts.from_uptime_kuma({"alerts": []})
    assert "uptime_kuma" in alerts.PARSERS
    bad = copy.deepcopy(load("down"))
    bad["monitor"]["tags"] = "not a list"  # malformed tags are skipped, not a server error
    [a] = alerts.from_uptime_kuma(bad)
    assert a["labels"]["service"] == "checkout-api"

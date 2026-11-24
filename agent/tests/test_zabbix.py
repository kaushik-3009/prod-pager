"""Zabbix input. The fixtures are real bodies sent by examples/zabbix on Zabbix 7.0.32 (E31)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from pageragent import alerts

ROOT = Path(__file__).resolve().parents[2]
FIX = Path(__file__).parent / "fixtures"
JS = ROOT / "examples/zabbix/pager-webhook.js"
YAML = ROOT / "examples/zabbix/pager-mediatype.yaml"


def load(name: str) -> dict[str, Any]:
    return json.loads((FIX / f"zabbix-7.0.32-{name}.json").read_text())


def test_a_new_problem_becomes_one_alert() -> None:
    [a] = alerts.from_zabbix(load("problem"))
    assert a["labels"]["alertname"] == "High HTTP error rate on checkout-web"
    assert a["labels"]["service"] == "checkout"  # from the problem tag
    assert a["labels"]["host"] == "checkout-web"
    assert a["labels"]["severity"] == "High"
    assert a["labels"]["env"] == "lab"
    assert a["labels"]["source"] == "zabbix"
    assert a["annotations"]["summary"] == "High HTTP error rate on checkout-web (Errors: 37)"
    assert a["annotations"]["description"].startswith("Checkout returns 5xx")
    assert a["startsAt"] == "2026-11-24T23:11:04"


def test_recoveries_and_updates_are_not_investigated() -> None:
    assert alerts.from_zabbix(load("recovery")) == []
    assert alerts.from_zabbix(load("update")) == []


def test_without_a_service_tag_the_host_is_the_service() -> None:
    body = load("problem")
    body["tags"] = []
    [a] = alerts.from_zabbix(body)
    assert a["labels"]["service"] == "checkout-web"


def test_other_payloads_are_rejected() -> None:
    with pytest.raises(alerts.AlertError):
        alerts.from_zabbix({"alerts": []})
    assert "zabbix" in alerts.PARSERS


def _yaml_script() -> str:
    lines = YAML.read_text().splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.strip() == "script: |")
    indent = len(lines[start + 1]) - len(lines[start + 1].lstrip())
    out = []
    for ln in lines[start + 1 :]:
        if ln.strip() and len(ln) - len(ln.lstrip()) < indent:
            break
        out.append(ln[indent:])
    return "\n".join(out).strip()


def test_the_importable_media_type_carries_the_reviewed_script_and_no_token() -> None:
    assert _yaml_script() == JS.read_text().strip()
    text = YAML.read_text()
    assert "- name: token\n" in text and "value: '{EVENT.TAGSJSON}'" in text


NODE_HARNESS = """
const fs = require('fs');
const [script, value, status] = process.argv.slice(1);
const sent = {headers: [], body: null, url: null};
global.HttpRequest = function () {
  this.addHeader = h => sent.headers.push(h);
  this.post = (url, body) => { sent.url = url; sent.body = JSON.parse(body); return 'resp'; };
  this.getStatus = () => Number(status);
};
try {
  const out = new Function('value', fs.readFileSync(script, 'utf8'))(value);
  console.log(JSON.stringify({ok: out, sent}));
} catch (e) {
  console.log(JSON.stringify({error: String(e), sent}));
}
"""


def run_script(params: dict[str, str], status: int = 202) -> dict[str, Any]:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    out = subprocess.run(
        [node, "-e", NODE_HARNESS, str(JS), json.dumps(params), str(status)],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    result: dict[str, Any] = json.loads(out.stdout)
    return result


PARAMS = {
    "url": "http://pager:8085/alerts/zabbix",
    "token": "t0k",
    "event_id": "7",
    "event_value": "1",
    "event_update": "0",
    "event_name": "Disk full",
    "severity": "High",
    "host": "db1",
    "tags": '[{"tag":"service","value":"orders"}]',
    "event_date": "2026.11.24",
    "event_time": "10:00:00",
    "trigger_description": "{TRIGGER.DESCRIPTION}",
    "opdata": "",
}


def test_the_script_sends_what_the_parser_reads() -> None:
    r = run_script(PARAMS)
    assert r["ok"] == "OK"
    assert "X-Pager-Token: t0k" in r["sent"]["headers"]
    assert r["sent"]["body"]["description"] == ""  # an unresolved macro is blanked, not sent
    [a] = alerts.from_zabbix(r["sent"]["body"])
    assert a["labels"]["service"] == "orders" and a["startsAt"] == "2026-11-24T10:00:00"


def test_the_script_fails_loudly_so_zabbix_retries_and_shows_the_error() -> None:
    r = run_script({**PARAMS, "token": ""}, status=401)
    assert "Pager returned HTTP 401" in r["error"]
    assert not any(h.startswith("X-Pager-Token") for h in r["sent"]["headers"])

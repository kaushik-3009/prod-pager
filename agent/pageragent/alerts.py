"""Turn alert-platform webhooks into the alert list the agent investigates.

Prometheus Alertmanager and Grafana Alerting both POST a body with an `alerts`
array of {status, labels, annotations, startsAt}; Grafana adds fields Pager
ignores. Resolved alerts are dropped. Label and annotation values are data from
the alerting system: they reach the model inside the alert message, which the
prompt tells it to treat as data, and they are size-capped here.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

MAX_ALERTS = 20
MAX_VALUE_CHARS = 500
MAX_LABELS = 40


class AlertError(ValueError):
    """The payload is not an alert webhook Pager understands."""


def _strings(d: Any, where: str) -> dict[str, str]:
    if d is None:
        return {}
    if not isinstance(d, dict):
        raise AlertError(f"{where} must be an object")
    items = list(d.items())[:MAX_LABELS]
    return {str(k)[:100]: str(v)[:MAX_VALUE_CHARS] for k, v in items}


def from_webhook(payload: Any) -> list[dict[str, Any]]:
    """Firing alerts from an Alertmanager or Grafana Alerting webhook body (or a bare list)."""
    raw = payload.get("alerts") if isinstance(payload, dict) else payload
    if not isinstance(raw, list):
        raise AlertError("expected an object with an 'alerts' array (Alertmanager or Grafana webhook)")
    out = []
    for i, a in enumerate(raw):
        if not isinstance(a, dict):
            raise AlertError(f"alerts[{i}] must be an object")
        if str(a.get("status", "firing")).lower() != "firing":
            continue
        labels = _strings(a.get("labels"), f"alerts[{i}].labels")
        if not labels.get("alertname"):
            raise AlertError(f"alerts[{i}].labels.alertname is required")
        out.append(
            {
                "status": "firing",
                "labels": labels,
                "annotations": _strings(a.get("annotations"), f"alerts[{i}].annotations"),
                "startsAt": str(a.get("startsAt", ""))[:40],
            }
        )
        if len(out) == MAX_ALERTS:
            break
    return out


def group_key(alerts: list[dict[str, Any]]) -> str:
    """Stable id for an alert group: the sorted (alertname, service) pairs, hashed."""
    pairs = sorted(
        {
            (a["labels"].get("alertname", ""), a["labels"].get("service", a["labels"].get("job", "")))
            for a in alerts
        }
    )
    return hashlib.sha256(json.dumps(pairs).encode()).hexdigest()[:16]


# ---- vendor webhooks (built from published formats; untested against the live services) ----


def _alert(name: str, labels: dict[str, Any], summary: str, starts: Any = "") -> dict[str, Any]:
    clean = _strings({k: v for k, v in labels.items() if v not in (None, "")}, "labels")
    clean["alertname"] = str(name)[:MAX_VALUE_CHARS] or "alert"
    return {
        "status": "firing",
        "labels": clean,
        "annotations": _strings({"summary": summary}, "annotations"),
        "startsAt": str(starts or "")[:40],
    }


def from_pagerduty(payload: Any) -> list[dict[str, Any]]:
    """PagerDuty v3 webhook: incident.triggered (or reopened) becomes one firing alert."""
    event = payload.get("event") if isinstance(payload, dict) else None
    if not isinstance(event, dict) or not isinstance(event.get("data"), dict):
        raise AlertError("expected a PagerDuty v3 webhook with event.data")
    if event.get("event_type") not in ("incident.triggered", "incident.reopened"):
        return []  # acknowledged, resolved, annotated, ...: nothing to investigate
    d = event["data"]
    labels = {
        "service": (d.get("service") or {}).get("summary"),
        "severity": d.get("urgency"),
        "priority": (d.get("priority") or {}).get("summary"),
        "pagerduty_incident": d.get("id"),
        "source": "pagerduty",
    }
    return [_alert(str(d.get("title", "")), labels, str(d.get("title", "")), event.get("occurred_at"))]


def from_opsgenie(payload: Any) -> list[dict[str, Any]]:
    """Opsgenie alert webhook: action Create becomes one firing alert; tags k:v become labels."""
    if not isinstance(payload, dict) or not isinstance(payload.get("alert"), dict):
        raise AlertError("expected an Opsgenie webhook with an alert object")
    if payload.get("action") != "Create":
        return []
    a = payload["alert"]
    labels: dict[str, Any] = {
        "priority": a.get("priority"),
        "opsgenie_alert": a.get("alertId"),
        "source": "opsgenie",
    }
    for tag in a.get("tags") or []:
        if isinstance(tag, str) and ":" in tag:
            k, v = tag.split(":", 1)
            labels.setdefault(k.strip(), v.strip())
    labels.setdefault("service", a.get("entity"))
    return [_alert(str(a.get("message", "")), labels, str(a.get("message", "")), a.get("createdAt"))]


def from_datadog(payload: Any) -> list[dict[str, Any]]:
    """Datadog webhook using Pager's payload template (docs/INTEGRATIONS.md): Triggered alerts only."""
    if not isinstance(payload, dict) or "title" not in payload:
        raise AlertError("expected Pager's Datadog payload template (title, alert_transition, tags, ...)")
    if str(payload.get("alert_transition", "Triggered")) not in ("Triggered", "Re-Triggered"):
        return []
    labels: dict[str, Any] = {
        "priority": payload.get("priority"),
        "datadog_event": payload.get("id"),
        "source": "datadog",
    }
    for tag in str(payload.get("tags") or "").split(","):
        if ":" in tag:
            k, v = tag.split(":", 1)
            labels.setdefault(k.strip(), v.strip())
    summary = str(payload.get("body") or payload.get("title"))
    return [_alert(str(payload["title"]), labels, summary, payload.get("date"))]


def _safe_url(url: Any) -> str:
    """Scheme, host, port and path only: no credentials, query or fragment (they can hold secrets)."""
    from urllib.parse import urlsplit

    try:
        u = urlsplit(str(url))
        host = u.hostname or ""
        port = f":{u.port}" if u.port else ""
    except ValueError:
        return ""
    return f"{u.scheme}://{host}{port}{u.path}" if u.scheme and host else ""


def from_uptime_kuma(payload: Any) -> list[dict[str, Any]]:
    """Uptime Kuma webhook notification (JSON): a DOWN heartbeat becomes one firing alert.

    Checked against Uptime Kuma 1.23.16. UP, PENDING and MAINTENANCE heartbeats, and the
    "test notification" (no heartbeat), are not investigated. A monitor tag named
    `service` names the service; otherwise the monitor's name does.
    """
    if not isinstance(payload, dict) or "msg" not in payload:
        raise AlertError("expected an Uptime Kuma webhook with heartbeat, monitor and msg")
    hb, mon = payload.get("heartbeat"), payload.get("monitor")
    if not isinstance(hb, dict) or not isinstance(mon, dict):
        return []  # Kuma's "Test" button sends msg only
    if hb.get("status") != 0:
        return []
    tags = {
        str(t.get("name")): str(t.get("value") or "")
        for t in mon.get("tags") or []
        if isinstance(t, dict) and t.get("name")
    }
    target = _safe_url(mon.get("url")) if mon.get("url") else ""
    if not target and mon.get("hostname"):
        target = f"{mon['hostname']}" + (f":{mon['port']}" if mon.get("port") else "")
    labels: dict[str, Any] = {
        **tags,
        "monitor": mon.get("name"),
        "monitor_type": mon.get("type"),
        "target": target,
        "uptime_kuma_monitor": mon.get("id"),
        "source": "uptime_kuma",
    }
    labels["service"] = tags.get("service") or mon.get("name")
    starts = ""
    if hb.get("time"):
        starts = str(hb["time"]).replace(" ", "T") + str(hb.get("timezoneOffset") or "")
    alert = _alert("MonitorDown", labels, str(hb.get("msg") or payload.get("msg") or ""), starts)
    if mon.get("description"):
        alert["annotations"]["description"] = str(mon["description"])[:MAX_VALUE_CHARS]
    return [alert]


def from_zabbix(payload: Any) -> list[dict[str, Any]]:
    """Body sent by Pager's Zabbix media type (examples/zabbix): a new problem becomes one alert.

    Checked against Zabbix 7.0.32. Recoveries (event_value 0) and updates to an existing
    problem (acknowledgements, comments: event_update 1) are not investigated. A problem tag
    named `service` names the service; otherwise the host does.
    """
    if not isinstance(payload, dict) or payload.get("source") != "zabbix":
        raise AlertError("expected the body sent by Pager's Zabbix media type (source: zabbix)")
    if str(payload.get("event_value")) != "1" or str(payload.get("event_update", "0")) == "1":
        return []
    tags: dict[str, Any] = {}
    for t in payload.get("tags") or []:
        if isinstance(t, dict) and t.get("tag"):
            tags.setdefault(str(t["tag"]), t.get("value") or "")
    labels: dict[str, Any] = {
        **tags,
        "host": payload.get("host"),
        "severity": payload.get("severity"),
        "zabbix_event": payload.get("event_id"),
        "source": "zabbix",
    }
    labels["service"] = tags.get("service") or payload.get("host")
    started = str(payload.get("started") or "")
    if len(started) >= 19 and started[4] == ".":  # Zabbix's "2026.11.24 23:01:02"
        started = started[:10].replace(".", "-") + "T" + started[11:19]
    summary = str(payload.get("name") or "")
    if payload.get("opdata"):
        summary += f" ({payload['opdata']})"
    alert = _alert(str(payload.get("name") or "ZabbixProblem"), labels, summary, started)
    if payload.get("description"):
        alert["annotations"]["description"] = str(payload["description"])[:MAX_VALUE_CHARS]
    return [alert]


PARSERS = {
    "alertmanager": from_webhook,
    "uptime_kuma": from_uptime_kuma,
    "zabbix": from_zabbix,
    "grafana": from_webhook,
    "pagerduty": from_pagerduty,
    "opsgenie": from_opsgenie,
    "datadog": from_datadog,
}


def verify_pagerduty(body: bytes, header: str | None, secret: str) -> bool:
    """PagerDuty signs the raw body: X-PagerDuty-Signature: v1=<hex HMAC-SHA256>[,v1=...]."""
    import hmac

    if not header:
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    sigs = [s.strip().removeprefix("v1=") for s in header.split(",") if s.strip().startswith("v1=")]
    return any(hmac.compare_digest(expected, s) for s in sigs)

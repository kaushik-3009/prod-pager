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

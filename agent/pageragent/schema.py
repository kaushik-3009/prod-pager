"""Incident report schema and its validation (DESIGN §5 "Agent", I2).

The report is what gets scored, so the scored fields are closed vocabularies
(Mechanism, ActionType) and exact strings (service). Free text is for humans.
Mechanism and ActionType are copied, not imported, from the bench so this
package never reaches the fault catalogue (I3); a test keeps the copies equal.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class Mechanism(StrEnum):
    CODE_REGRESSION = "code_regression"
    CONFIG_REGRESSION = "config_regression"
    MISSING_INDEX = "missing_index"
    LOCK_CONTENTION = "lock_contention"
    CONN_POOL_EXHAUSTION = "conn_pool_exhaustion"
    DB_CONN_LIMIT = "db_conn_limit"
    HEAVY_QUERY = "heavy_query"
    MEMORY_LEAK = "memory_leak"
    CPU_THROTTLING = "cpu_throttling"
    NOISY_NEIGHBOR = "noisy_neighbor"
    DOWNSTREAM_LATENCY = "downstream_latency"
    DOWNSTREAM_ERRORS = "downstream_errors"
    RETRY_STORM = "retry_storm"
    RATE_LIMIT_MISCONFIG = "rate_limit_misconfig"
    CACHE_UNAVAILABLE = "cache_unavailable"
    CACHE_MEMORY_EXHAUSTED = "cache_memory_exhausted"
    DISK_FULL = "disk_full"
    CERT_EXPIRED = "cert_expired"
    DNS_FAILURE = "dns_failure"
    NETWORK_PARTITION = "network_partition"
    POISON_MESSAGE = "poison_message"
    CONSUMER_STALLED = "consumer_stalled"
    FEATURE_FLAG = "feature_flag"
    FD_EXHAUSTION = "fd_exhaustion"


class ActionType(StrEnum):
    ROLLBACK = "rollback"  # target: service
    RESTART = "restart"  # target: service or datastore
    SET_FLAG = "set_flag"  # target: "flag=true|false"
    KILL_DB_SESSION = "kill_db_session"  # target: application_name
    CREATE_INDEX = "create_index"  # target: index name
    RAISE_CPU_LIMIT = "raise_cpu_limit"  # target: service
    RAISE_FD_LIMIT = "raise_fd_limit"  # target: service
    STOP_CONTAINER = "stop_container"  # target: container/job name
    RESTORE_DNS = "restore_dns"  # target: hostname
    RECONNECT_NETWORK = "reconnect_network"  # target: service
    CLEAN_DISK = "clean_disk"  # target: service
    ROTATE_CERT = "rotate_cert"  # target: service
    MOVE_TO_DLQ = "move_to_dlq"  # target: stream
    DELETE_KEYS = "delete_keys"  # target: key pattern
    SCALE = "scale"  # target: service


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TimelineEntry(_Strict):
    ts: str = Field(description="ISO-8601 or relative time, as seen in the evidence")
    event: str


class Hypothesis(_Strict):
    service: str
    mechanism: Mechanism
    statement: str
    evidence_for: list[str] = Field(default_factory=list, description="Evidence ids, e.g. 'E3'")
    evidence_against: list[str] = Field(default_factory=list)
    status: Literal["confirmed", "likely", "open", "ruled_out"]


class RootCause(_Strict):
    service: str = Field(
        description="The component whose change or state is the cause. One of the known services, "
        "or the exact name of another container/job/client found in the evidence."
    )
    mechanism: Mechanism
    explanation: str


class Remediation(_Strict):
    action_type: ActionType
    target: str = Field(description="Service, container, flag=value, application_name, index name, ...")
    params: dict[str, str] = Field(default_factory=dict)
    rationale: str
    evidence_refs: list[str] = Field(min_length=1, description="Evidence ids that justify the action")


class IncidentReport(_Strict):
    summary: str
    timeline: list[TimelineEntry]
    hypotheses: list[Hypothesis] = Field(min_length=1)
    root_cause: RootCause
    confidence: float = Field(ge=0.0, le=1.0)
    remediation: Remediation
    unknowns: list[str] = Field(
        default_factory=list, description="What could not be checked (backend errors, missing data)"
    )
    postmortem_md: str

    def cited_ids(self) -> list[str]:
        """Every evidence id the report cites, remediation first, without duplicates."""
        refs = list(self.remediation.evidence_refs)
        for h in self.hypotheses:
            refs += h.evidence_for + h.evidence_against
        return list(dict.fromkeys(refs))


def report_tool_schema() -> dict[str, object]:
    """JSON schema used as the input_schema of the submit_report tool."""
    return IncidentReport.model_json_schema()


def validate_report(args: dict[str, Any], evidence_ids: set[str]) -> tuple[dict[str, Any] | None, str | None]:
    """Schema-check a report and confirm every cited evidence id exists.

    Returns (normalized_report, None) or (None, error_message); the message is shown to the model.
    """
    try:
        report = IncidentReport.model_validate(args)
    except ValidationError as e:
        return None, "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()[:8])
    missing = sorted(set(report.cited_ids()) - evidence_ids)
    if missing:
        return None, f"cited evidence ids that do not exist: {missing} (known: E1..E{len(evidence_ids)})"
    return report.model_dump(mode="json"), None

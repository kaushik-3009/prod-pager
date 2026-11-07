"""Incident report schema (DESIGN §5 "Agent").

The report is what gets scored, so the scored fields are closed vocabularies
(Mechanism, ActionType) and exact strings (service). Free text is for humans.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .taxonomy import ActionType, Mechanism

SERVICES = (
    "gateway",
    "auth",
    "orders",
    "inventory",
    "payments",
    "worker",
    "notifications",
    "provider",
    "provider-b",
    "postgres",
    "redis",
)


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


def report_tool_schema() -> dict[str, object]:
    """JSON schema used as the input_schema of the submit_report tool."""
    return IncidentReport.model_json_schema()

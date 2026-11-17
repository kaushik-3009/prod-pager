"""Pager's investigator: reads an alert, gathers evidence with read-only tools,
and submits a structured incident report whose citations are checked.

This module is the package's public API. Code outside `pageragent` (the bench,
the operator tool, tests of those) imports only the names below.
"""

from __future__ import annotations

from .graph import Budget, State
from .investigation import STRATEGIES, Strategy, investigate
from .llm import ModelClient, ModelError, ScriptedModel, make_model
from .schema import IncidentReport, validate_report
from .transcript import load_evidence_ids

__all__ = [
    "STRATEGIES",
    "Budget",
    "IncidentReport",
    "ModelClient",
    "ModelError",
    "ScriptedModel",
    "State",
    "Strategy",
    "investigate",
    "load_evidence_ids",
    "make_model",
    "validate_report",
]

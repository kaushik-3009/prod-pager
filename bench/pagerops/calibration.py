"""The benchmark's record for a stated confidence, shown to the approver.

The model's confidence is its own claim. Next to it the approval page shows how
often benchmark reports at that confidence were right (E25), so a person can
weigh it. Built from ground truth, so it lives on the approval side and never
reaches the agent (DESIGN I3).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

TABLE = Path(__file__).resolve().parents[2] / "evidence" / "calibration-glm-e14.json"
SOURCE = "E14, GLM-5.3-flash"


def track_record(confidence: Any, table: Path = TABLE) -> dict[str, Any] | None:
    """The bin a confidence falls in, with its right/total counts, or None if unavailable."""
    if (
        isinstance(confidence, bool)
        or not isinstance(confidence, int | float)
        or not math.isfinite(confidence)
    ):
        return None
    if not 0.0 <= confidence <= 1.0:
        return None
    try:
        bins = json.loads(table.read_text())["bins"]
    except (OSError, ValueError, KeyError):
        return None
    for b in bins:
        if b["lo"] <= confidence < b["hi"] or (b["hi"] == 1.0 and confidence == 1.0):
            return {"lo": b["lo"], "hi": b["hi"], "right": b["right"], "of": b["of"], "source": SOURCE}
    return None

"""transcript.jsonl: an append-only record of every model call, tool call and outcome.

Event kinds: request_attempt, request_failed, request_replayed, budget, llm,
tool (carries evidence_id), report_attempt and finish. Scoring, replay and
evidence checks read it back.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any


class Transcript:
    def __init__(self, path: Path | None) -> None:
        self.path = path
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, kind: str, **data: Any) -> None:
        if self.path:
            with self.path.open("a") as f:
                f.write(json.dumps({"ts": time.time(), "kind": kind, **data}, default=str) + "\n")


def read_events(path: str | Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def load_evidence_ids(path: str | Path) -> set[str]:
    """Evidence ids (E1, E2, ...) recorded by tool events in a transcript."""
    return {e["evidence_id"] for e in read_events(path) if e.get("kind") == "tool" and e.get("evidence_id")}

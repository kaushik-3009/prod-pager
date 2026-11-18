"""Audit the request-size stops of one condition in a campaign archive (ADR-0010).

Reports how many assistant bytes were thinking blocks (recorded, never sent by
the OpenRouter client) and which runs ended on the request-size cap.

    .venv/bin/python scripts/request_size_audit.py <extracted>/conditions/glm-tool_agent
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def main(condition: Path) -> None:
    total = thinking = runs = 0
    stops: list[tuple[str, int]] = []
    for path in sorted(condition.glob("incidents/*/agent/transcript.jsonl")):
        runs += 1
        for line in path.read_text().splitlines():
            event = json.loads(line)
            if event.get("kind") == "llm":
                for block in (event.get("response") or {}).get("content", []):
                    size = len(json.dumps(block))
                    total += size
                    thinking += size if block.get("type") == "thinking" else 0
            reason = str(event.get("reason", ""))
            if event.get("kind") == "finish" and reason.startswith("request envelope"):
                stops.append((path.parts[-3], int(reason.split()[2])))
    print(f"transcripts {runs}")
    print(f"assistant block bytes {total}, thinking {thinking} ({thinking / max(total, 1):.3f})")
    sizes = [s for _, s in stops]
    print(f"size-cap stops {len(stops)}" + (f", envelope {min(sizes)}..{max(sizes)} bytes" if sizes else ""))
    for name, size in stops:
        print(f"  {name} {size}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))

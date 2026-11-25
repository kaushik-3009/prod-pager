"""Print one version's section of CHANGELOG.md (used for GitHub release notes).

    python3 scripts/changelog_section.py 0.5.0
"""

from __future__ import annotations

import re
import sys
from pathlib import Path


def section(text: str, version: str) -> str:
    lines = text.splitlines()
    heading = re.compile(rf"^## v{re.escape(version)}(?=[:\s]|$)")  # 0.1 must not match v0.1.0
    start = next((i for i, ln in enumerate(lines) if heading.match(ln)), None)
    if start is None:
        raise SystemExit(f"CHANGELOG.md has no '## v{version}' heading")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    return "\n".join(lines[start + 1 : end]).strip() + "\n"


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    sys.stdout.write(section((root / "CHANGELOG.md").read_text(), sys.argv[1]))

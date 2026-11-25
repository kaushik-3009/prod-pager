"""scripts/changelog_section.py: release notes are exactly one version's section."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("changelog_section", ROOT / "scripts" / "changelog_section.py")
assert spec is not None and spec.loader is not None
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

TEXT = "# Changelog\n\n## v0.2.0: two (2026)\n\n- b\n\n## v0.1.0: one\n\n- a\n"


def test_one_section_only() -> None:
    assert mod.section(TEXT, "0.2.0") == "- b\n"
    assert mod.section(TEXT, "0.1.0") == "- a\n"


def test_missing_version_fails_and_prefixes_do_not_match() -> None:
    with pytest.raises(SystemExit, match=r"no '## v0.3.0'"):
        mod.section(TEXT, "0.3.0")
    with pytest.raises(SystemExit):
        mod.section(TEXT, "0.1")  # must not match v0.1.0


def test_the_current_version_has_notes() -> None:
    import tomllib

    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    assert mod.section((ROOT / "CHANGELOG.md").read_text(), version).strip()

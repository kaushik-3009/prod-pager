#!/usr/bin/env bash
# Install the project and development tools into .venv (locked with uv when available).
set -euo pipefail
cd "$(dirname "$0")/.."
if command -v uv >/dev/null; then
  uv sync --frozen --extra dev
else
  echo 'uv not found; installing unlocked dependencies with pip' >&2
  python3 -m venv .venv
  .venv/bin/pip install -q -e '.[dev]'
fi

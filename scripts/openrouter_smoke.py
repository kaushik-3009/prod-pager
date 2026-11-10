#!/usr/bin/env python3
"""Make one OpenRouter request and save the response for inspection."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from pageragent.openrouter import OpenRouterModel


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", choices=("relace", "morph", "darkbloom"), required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error(f"output already exists: {args.out}")
    model = OpenRouterModel(providers=(args.provider,), max_tokens=1024, max_attempts=1)
    response = model.create(
        "Use the provided tool to answer the user's request.",
        [{"role": "user", "content": "Call record_value with the value hello."}],
        [
            {
                "name": "record_value",
                "description": "Record a short value.",
                "input_schema": {
                    "type": "object",
                    "properties": {"value": {"type": "string"}},
                    "required": ["value"],
                },
            }
        ],
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x") as output:
        output.write(json.dumps(response, indent=2) + "\n")
    errors = []
    calls = [b for b in response.get("content", []) if b.get("type") == "tool_use"]
    if not calls or any("_unparseable_arguments" in b.get("input", {}) for b in calls):
        errors.append("no successfully parsed tool call")
    if not response.get("provider"):
        errors.append("provider missing")
    if response.get("usage", {}).get("cost_usd") is None:
        errors.append("usage.cost_usd missing")
    if errors:
        print(f"Saved response to {args.out}; validation failed: {', '.join(errors)}")
        return 1
    print(f"Saved validated response to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

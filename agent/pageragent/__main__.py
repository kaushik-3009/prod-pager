"""CLI: python -m pageragent investigate --alerts alerts.json --out runs/x/incidents/007-foo/agent"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import STRATEGIES, Budget, investigate
from .llm import BACKENDS, ModelClient, ScriptedModel, make_model


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="pageragent")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("investigate", help="investigate one alert group")
    p.add_argument("--alerts", required=True, help="JSON file: list of Alertmanager alerts")
    p.add_argument("--out", required=True)
    p.add_argument("--incident-id", required=True)
    p.add_argument("--backend", choices=BACKENDS, default="anthropic")
    p.add_argument(
        "--model", default=None, help="default: claude-opus-5-5 (anthropic), z-ai/glm-5.3-flash (openrouter)"
    )
    p.add_argument("--providers", default=None, help="openrouter provider order, e.g. relace,morph")
    p.add_argument(
        "--allow-provider-fallbacks",
        action="store_true",
        help="allow fallback only among the specified OpenRouter providers",
    )
    p.add_argument("--effort", default="medium")
    p.add_argument("--strategy", choices=STRATEGIES, default="tool_agent")
    p.add_argument("--replay", help="transcript.jsonl to replay instead of calling a model")
    p.add_argument("--no-runbooks", action="store_true")
    p.add_argument("--max-llm-calls", type=int, default=30)
    p.add_argument("--max-input-tokens", type=int, default=1_500_000)
    p.add_argument("--max-output-tokens", type=int, default=120_000)
    p.add_argument("--max-request-bytes", type=int, default=65_536)
    p.add_argument("--max-cost-usd", type=float)
    p.add_argument("--max-request-cost-usd", type=float, help="upper bound on provider charge per request")
    p.add_argument("--checkpoint", help="SQLite checkpoint file (resume on rerun)")
    p.add_argument("--deadline-s", type=float, default=180, help="total investigation deadline in seconds")
    a = ap.parse_args(argv)

    alerts = json.loads(Path(a.alerts).read_text())
    model: ModelClient = (
        ScriptedModel.from_transcript(a.replay)
        if a.replay
        else make_model(
            a.backend,
            a.model,
            a.effort,
            tuple(a.providers.split(",")) if a.providers else None,
            allow_provider_fallbacks=a.allow_provider_fallbacks,
        )
    )
    st = investigate(
        alerts,
        Path(a.out),
        a.incident_id,
        model,
        strategy=a.strategy,
        runbooks=not a.no_runbooks,
        budget=Budget(
            max_llm_calls=a.max_llm_calls,
            max_input_tokens=a.max_input_tokens,
            max_output_tokens=a.max_output_tokens,
            max_request_bytes=a.max_request_bytes,
            max_cost_usd=a.max_cost_usd,
            max_request_cost_usd=a.max_request_cost_usd,
        ),
        checkpoint=Path(a.checkpoint) if a.checkpoint else None,
        deadline_s=a.deadline_s,
    )
    rc = st["report"]["root_cause"] if st["report"] else None
    print(json.dumps({"status": st["status"], "root_cause": rc, "usage": st["usage"]}, indent=2))
    return 0 if st["status"] == "complete" else 1


if __name__ == "__main__":
    sys.exit(main())

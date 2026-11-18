#!/usr/bin/env bash
# Phase 1 GLM re-run (ADR-0010), split into two halves of 10 faults that are
# scored together. Half A: one fault per category plus a second database
# fault, chosen by that rule before any results. Half B: the rest of E14's 20.
#   scripts/p1_campaign.sh a|b [DATE] [FAULT]   (needs `make up`, k6 on PATH, OPENROUTER_API_KEY)
# With FAULT, runs only that fault into runs/p1-glm-<half>-<DATE>-<FAULT>; scripts/p1_resume.sh
# uses this so a container restart loses at most one incident. Score every directory together:
#   .venv/bin/pagerbench score runs/p1-glm-a-* runs/p1-glm-b-* --truth catalog --out <card>
set -euo pipefail
A=redis-memory-full,gateway-retry-storm,db-lock-contention,db-connection-hog,provider-slow,orders-bad-deploy-pricing,flag-new-pricing,gateway-fd-limit,dns-mail-relay-missing,queue-poison-message
B=gateway-rate-limit,notifications-timeout-config,payments-bad-provider-url,provider-cert-expired,provider-errors,inventory-n-plus-one,orders-conn-leak,worker-consumer-deadlock,worker-disk-full,worker-network-partition
case "${1:-}" in
  a) faults=$A ;;
  b) faults=$B ;;
  *) echo "usage: $0 a|b [DATE] [FAULT]" >&2; exit 2 ;;
esac
out="runs/p1-glm-$1-${2:-$(date -u +%Y%m%d)}"
if [ -n "${3:-}" ]; then
  [[ ",$faults," == *",$3,"* ]] || { echo "$3 is not in half $1" >&2; exit 2; }
  faults=$3 out="$out-$3"
fi
exec .venv/bin/python -m pagerbench run --faults "$faults" --reps 1 --seed 20261118 \
  --agent llm --backend openrouter --model z-ai/glm-5.3-flash \
  --providers relace,wafer,tenstorrent,gmicloud,novita --provider-fallbacks \
  --strategies tool_agent,single_prompt --no-runbooks \
  --max-llm-calls 30 --deadline 120 --finalize-after 100 \
  --max-cost-usd 0.20 --max-request-cost-usd 0.003 --out "$out"

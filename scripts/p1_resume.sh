#!/usr/bin/env bash
# Run each fault of a Phase 1 half as its own run, skipping faults already
# finished in an earlier run directory of that half. Safe to re-run after a
# container restart. Before each fault it starts Docker, brings the lab up and
# gives Tempo a fresh volume: under this host's load Tempo reaches its 256 MiB
# limit within about 20 minutes and then OOM-loops replaying its WAL (CONTRIBUTING.md,
# known traps). A run during which Tempo restarted is moved to runs/p1-excluded/
# (never scored) and retried once.
#   scripts/p1_resume.sh b 20261118
set -euo pipefail
half=$1 date=$2
faults=$(sed -n "s/^${half^^}=//p" scripts/p1_campaign.sh | tr ',' ' ')
done_in() {  # did some run of this half already finish this fault (any terminal incident status)?
  .venv/bin/python - "$1" runs/p1-glm-"$half"-"$date"*/incidents/*-"$1"/result.json <<'PY'
import json, sys
from pathlib import Path
done = any(json.loads(Path(p).read_text()).get("status") in ("detected", "undetected", "invalid") for p in sys.argv[2:] if Path(p).is_file())
sys.exit(0 if done else 1)
PY
}
fresh_lab() {
  if ! docker info >/dev/null 2>&1; then
    setsid nohup dockerd >/tmp/dockerd.log 2>&1 </dev/null &
    for _ in $(seq 60); do docker info >/dev/null 2>&1 && break; sleep 1; done
  fi
  make up >/dev/null
  docker compose -f deploy/compose.yaml rm -sf tempo >/dev/null
  docker volume rm pager_tempodata >/dev/null 2>&1 || true
  make up >/dev/null
}
for f in $faults; do
  for attempt in 1 2; do
    if done_in "$f"; then echo "skip $f (done)"; break; fi
    fresh_lab
    out="runs/p1-glm-$half-$date-$f"
    rm -rf "$out"  # a partial run of this fault from before a restart
    echo "run $f (attempt $attempt)"
    scripts/p1_campaign.sh "$half" "$date" "$f" || echo "run $f exited $?"
    restarts=$(docker inspect pager-tempo-1 --format '{{.RestartCount}}')
    if [ "$restarts" != 0 ]; then
      mkdir -p runs/p1-excluded
      mv "$out" "runs/p1-excluded/$(basename "$out")-tempo-restarted-$attempt"
      echo "tempo restarted $restarts times during $f; run excluded"
    fi
  done
done
echo "half $half complete"

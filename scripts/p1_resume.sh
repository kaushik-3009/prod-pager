#!/usr/bin/env bash
# Run each fault of a Phase 1 half as its own run, skipping faults already
# scored in an earlier run directory of that half. Safe to re-run after a
# container restart: it starts Docker, brings the lab up and clears a
# crash-looping Tempo (AGENTS.md, known traps) before each fault.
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
for f in $faults; do
  if done_in "$f"; then echo "skip $f (done)"; continue; fi
  if ! docker info >/dev/null 2>&1; then
    setsid nohup dockerd >/tmp/dockerd.log 2>&1 </dev/null &
    for _ in $(seq 60); do docker info >/dev/null 2>&1 && break; sleep 1; done
  fi
  make up >/dev/null
  if [ "$(docker inspect pager-tempo-1 --format '{{.RestartCount}}')" != 0 ]; then
    echo "tempo crash-looping; resetting its volume"
    docker compose -f deploy/compose.yaml rm -sf tempo >/dev/null
    docker volume rm pager_tempodata >/dev/null
    make up >/dev/null
  fi
  rm -rf "runs/p1-glm-$half-$date-$f"  # a partial run of this fault from before a restart
  echo "run $f"
  scripts/p1_campaign.sh "$half" "$date" "$f"
done
echo "half $half complete"

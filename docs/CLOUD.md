# Cloud setup for Pager

This guide adapts the checkout to the managed Linux environment. The setup
script at `/workspace/environment-setup/install.sh` installs tools and prepares
local runtime files; it is not part of this repository. Keep generated
configuration and certificates under ignored `runtime/`.

## Tools and environment

Use Go **1.27.3**, matching `sut/go.mod`. The setup script installs it at
`/workspace/.tools/go`; do not substitute a floating Go version. It also sets
up Python 3.12, uv, golangci-lint and caches. Export the tool and cache paths in
the shell used for builds and runs:

```bash
export PATH=/workspace/.tools/go/bin:/workspace/.tools/golangci-lint-2.15.0-linux-amd64:/workspace/.tools/k6-v2.3.0-linux-amd64:$PATH
export UV_CACHE_DIR=/workspace/.cache/uv GOMODCACHE=/workspace/.cache/go-mod GOCACHE=/workspace/.cache/go-build GOPATH=/workspace/.tools/gopath GOLANGCI_LINT_CACHE=/workspace/.cache/golangci-lint GOMAXPROCS=2
```

Use the installed modern k6 (2.3.0 in the validated environment). Pager does
not need the obsolete `--no-summary` flag; it was removed from newer k6
releases. Create the venv and install the project if they are not already
present:

```bash
uv venv .venv --python python3
uv pip install --python .venv/bin/python -e '.[dev]'
make build certs
```

## Container file access and certificates

Compose bind mounts require container users to traverse their host directories
and read the mounted files. Grant read/traverse access to deployment
configuration and certificate directories as needed:

```bash
find deploy -type d -exec chmod a+rx {} +
find deploy -type f -exec chmod a+r {} +
find runtime/certs/ca runtime/certs/provider -type d -exec chmod a+rx {} +
chmod a+r runtime/certs/ca/ca.crt
```

The CA private key must remain private and must never be mounted into a service
or made world-readable. The payments service only needs the CA certificate.
The provider needs its own lab certificate and key; grant access to those files
only as required by the container user. The certificate mounts are read-only.

## Compose routing for the cloud proxy

The cloud proxy must not intercept calls between Compose services. Generate the
ignored override from the rendered base service list, adding local service
names to both proxy exclusion variables:

```bash
python3 - <<'PY'
import json, subprocess
from pathlib import Path

base = json.loads(subprocess.check_output([
    "docker", "compose", "--profile", "ui", "-f", "deploy/compose.yaml", "config", "--format", "json"
]))
local = "localhost,127.0.0.1,::1," + ",".join(base["services"]) + ",mail-relay"
Path("runtime/cloud-compose.json").write_text(json.dumps({
    "services": {
        name: {"environment": {"NO_PROXY": local, "no_proxy": local}}
        for name in base["services"]
    }
}, indent=2))
PY
```

Render the base plus this override into a self-contained Compose file, then
select it for Pager's own Compose calls. Use an absolute path so the setting
survives resets and deploy operations:

```bash
docker compose --profile ui -f deploy/compose.yaml -f runtime/cloud-compose.json config --format json > runtime/cloud-base.json
export PAGER_COMPOSE_FILE="$(pwd)/runtime/cloud-base.json"
```

`PAGER_COMPOSE_FILE` is honored by `pagerbench`; its runtime deployment override
is still applied. The rendered file contains the cloud proxy exclusions, so
internal service requests continue to bypass the outbound proxy after resets.
Start and stop the stack with the same selected configuration:

```bash
make up COMPOSE="docker compose -f $PAGER_COMPOSE_FILE"
make down COMPOSE="docker compose -f $PAGER_COMPOSE_FILE"
```

## OpenRouter benchmark example

Provide `OPENROUTER_API_KEY` through the shell's secret environment mechanism;
do not put its value in this guide, a command history, or a file. After
completing the ordered smoke and provider checks in [handoff.md](handoff.md),
the three-fault benchmark can be run directly with Pager's installed CLI:

```bash
.venv/bin/python -m pagerbench run --faults flag-new-pricing,db-missing-index,queue-poison-message --reps 1 --seed 41 --agent llm --backend openrouter --providers morph --out runs/m3-agent-cloud-morph
```

`--providers morph` pins this run to the backup provider; use
`--providers relace` for Relace. Record provider, quantization, every incident,
measured usage cost and wall time. Keep all transcripts and failures, and stop
the stack after the run. Do not treat a cloud runtime without cgroup memory
enforcement as evidence for memory-sensitive fault behavior; describe the
runtime limitation with any results.

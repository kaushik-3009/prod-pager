SHELL := /bin/bash
ARCH ?= $(shell go env GOARCH)
COMPOSE := docker compose -f $(or $(PAGER_COMPOSE_FILE),deploy/compose.yaml)
PROM_IMAGE := prom/prometheus:v3.5.0
AM_IMAGE := prom/alertmanager:v0.28.1
PY := .venv/bin/python

FAULTS ?= db-missing-index
REPS ?= 1
SEED ?= 1
BACKEND ?= openrouter
MODEL ?=

.PHONY: help build image certs up up-ui down nuke ps mem smoke faults detect eval score reset load \
	test test-agent test-integration lint typecheck check-config site-data site

help: ## list targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "%-18s %s\n", $$1, $$2}'

build: ## cross-compile the SUT binary for the Docker VM
	cd sut && CGO_ENABLED=0 GOOS=linux GOARCH=$(ARCH) go build -trimpath -ldflags "-s -w" -o ../bin/sut-linux-$(ARCH) ./cmd/sut

image: build ## build pager-sut:dev from the host-built binary
	docker build -q -t pager-sut:dev -f deploy/sut.Dockerfile bin/

certs: ## lab CA + provider TLS cert (idempotent)
	$(PY) -m pagerbench certs

up: image certs ## start the lab: SUT + observability (no Grafana)
	$(COMPOSE) up -d --wait --wait-timeout 180

up-ui: image certs ## same, plus Grafana on :3000
	$(COMPOSE) --profile ui up -d --wait --wait-timeout 180

down: ## stop and remove containers (keeps volumes)
	$(COMPOSE) --profile ui down

nuke: ## stop and delete this project's volumes (fresh seed next time)
	$(COMPOSE) --profile ui down --volumes

ps: ## container status
	$(COMPOSE) ps

mem: ## per-container memory snapshot
	@docker stats --no-stream --format 'table {{.Name}}\t{{.MemUsage}}\t{{.CPUPerc}}' | sort

smoke: ## request flow + metrics + trace + logs against the running lab
	$(PY) tests/integration/smoke.py

faults: ## list the fault catalogue with ground truth
	$(PY) -m pagerbench list

detect: ## inject faults, measure detection, no agent (FAULTS=db-missing-index REPS=1 SEED=1; FAULTS=all for every fault)
	$(PY) -m pagerbench run --faults $(FAULTS) --reps $(REPS) --seed $(SEED)

eval: ## inject a fault and let the agent investigate, then score (FAULTS, BACKEND, MODEL)
	$(PY) -m pagerbench run --faults $(FAULTS) --reps $(REPS) --seed $(SEED) --agent llm --backend $(BACKEND) $(if $(MODEL),--model $(MODEL))

score: ## score a recorded run offline: make score RUN=runs/<dir>
	@test -n "$(RUN)" || { echo 'usage: make score RUN=runs/<dir>' >&2; exit 2; }
	$(PY) -m pagerbench score $(RUN)

reset: ## return the running lab to baseline
	$(PY) -m pagerbench reset

load: ## k6 baseline load (RATE, DURATION env)
	k6 run -e RATE=$${RATE:-20} -e DURATION=$${DURATION:-2m} loadgen/shop.js

test: ## all offline tests: Python, Go, and promtool alert-rule tests
	$(PY) -m pytest -q
	cd sut && go test -count=1 ./...
	docker run --rm --entrypoint promtool -v $(PWD)/deploy/prometheus:/p:ro -w /p/tests $(PROM_IMAGE) test rules slo_test.yml

test-agent: ## agent tests only (scripted model, no network, no Docker)
	$(PY) -m pytest -q agent/tests

test-integration: ## smoke + stop-a-service alert check (needs `make up`)
	$(PY) tests/integration/smoke.py --alert

lint: ## ruff + golangci-lint
	$(PY) -m ruff check bench agent scripts tests
	$(PY) -m ruff format --check bench agent scripts tests
	cd sut && golangci-lint run ./...

typecheck: ## mypy --strict + go vet
	$(PY) -m mypy
	cd sut && go vet ./...

check-config: ## promtool/amtool/compose validation (throwaway containers)
	docker run --rm --entrypoint promtool -v $(PWD)/deploy/prometheus:/p:ro $(PROM_IMAGE) check config /p/prometheus.yml
	docker run --rm --entrypoint promtool -v $(PWD)/deploy/prometheus:/p:ro $(PROM_IMAGE) check rules /p/rules/slo.yml
	docker run --rm --entrypoint amtool -v $(PWD)/deploy/alertmanager:/a:ro $(AM_IMAGE) check-config /a/alertmanager.yml
	$(COMPOSE) config -q && echo "compose: OK"

site-data: ## rebuild site/data from the committed E14 evidence
	$(PY) scripts/site_data.py

site: ## serve the static site on http://127.0.0.1:8811
	$(PY) -m http.server 8811 --bind 127.0.0.1 --directory site

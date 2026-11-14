SHELL := /bin/bash
ARCH ?= $(shell go env GOARCH)
COMPOSE := docker compose -f $(or $(PAGER_COMPOSE_FILE),deploy/compose.yaml)
PROM_IMAGE := prom/prometheus:v3.5.0
AM_IMAGE := prom/alertmanager:v0.28.1
PY := .venv/bin/python
VERCEL ?= vercel
VERCEL_PROJECT ?= prod-pager

.PHONY: help build image certs up up-ui down nuke ps mem smoke test-integration test-unit test-py test-rules \
	lint typecheck check-config reset faults detect load bench-load bench score site site-image site-up site-down site-vercel

help: ## list targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "%-18s %s\n", $$1, $$2}'

build: ## cross-compile the SUT binary for the Docker VM
	cd sut && CGO_ENABLED=0 GOOS=linux GOARCH=$(ARCH) go build -trimpath -ldflags "-s -w" -o ../bin/sut-linux-$(ARCH) ./cmd/sut

image: build ## build pager-sut:dev from the host-built binary
	docker build -q -t pager-sut:dev -f deploy/sut.Dockerfile bin/

certs: ## lab CA + provider TLS cert (idempotent)
	$(PY) -m pagerbench certs

up: image certs ## start SUT + observability (no Grafana)
	$(COMPOSE) up -d --wait --wait-timeout 180

up-ui: image certs ## same, plus Grafana on :3000
	$(COMPOSE) --profile ui up -d --wait --wait-timeout 180

down: ## stop and remove containers (keeps volumes)
	$(COMPOSE) --profile ui down

nuke: ## stop and delete this project's volumes (fresh seed next time)
	$(COMPOSE) --profile ui down --volumes

ps:
	$(COMPOSE) ps

mem: ## per-container memory snapshot
	@docker stats --no-stream --format 'table {{.Name}}\t{{.MemUsage}}\t{{.CPUPerc}}' | sort

smoke: ## request flow + metrics + trace + logs against the running stack
	python3 tests/integration/smoke.py

test-integration: ## smoke + stop-a-service alert check
	python3 tests/integration/smoke.py --alert

test-unit: ## Go + Python unit tests + alert-rule unit tests
	cd sut && go test -count=1 ./...
	$(MAKE) test-py
	$(MAKE) test-rules

test-py: ## Python (bench) unit tests
	.venv/bin/pytest -q

test-agent: ## agent tests (stubbed LLM and recorded transcripts; no network, no Docker)
	.venv/bin/pytest -q agent/tests

test-rules: ## promtool unit tests for SLO alert rules
	docker run --rm --entrypoint promtool -v $(PWD)/deploy/prometheus:/p:ro -w /p/tests $(PROM_IMAGE) test rules slo_test.yml

lint: ## golangci-lint + ruff + config validation
	cd sut && golangci-lint run ./...
	.venv/bin/ruff check bench agent scripts
	.venv/bin/ruff format --check bench agent scripts
	$(MAKE) check-config

typecheck: ## go vet + mypy --strict
	cd sut && go vet ./...
	.venv/bin/mypy

bench: ## show benchmark profiles; live runs require explicit --execute and --profile
	$(PY) -m pagercli benchmark $(BENCH_ARGS)

score: ## score existing runs offline: make score RUNS='runs/a runs/b'
	$(PY) -m pagerbench score $(RUNS)

site: ## build and validate the static portfolio; no model calls
	$(PY) scripts/build_site.py

site-image: site ## build the credential-free, non-root static website image
	args=(); if [[ -n "$${SITE_BUILD_SECRET:-}" ]]; then args+=(--secret "id=site_ca,src=$${SITE_BUILD_SECRET}"); fi; \
	docker build "$${args[@]}" -t pager-portfolio:$${SITE_TAG:-dev} -f deploy/site.Dockerfile dist/site

site-up: site-image ## serve the portfolio privately on localhost:8088
	docker compose -f deploy/site.compose.yaml up -d --wait

site-vercel: site ## deploy the curated static website to Vercel production (requires vercel login)
	$(VERCEL) --cwd dist/site deploy --prod --yes --project "$(VERCEL_PROJECT)" --create-if-missing

site-down: ## stop the separate portfolio server
	docker compose -f deploy/site.compose.yaml down

check-config: ## promtool/amtool/compose validation (runs in throwaway containers)
	docker run --rm --entrypoint promtool -v $(PWD)/deploy/prometheus:/p:ro $(PROM_IMAGE) check config /p/prometheus.yml
	docker run --rm --entrypoint promtool -v $(PWD)/deploy/prometheus:/p:ro $(PROM_IMAGE) check rules /p/rules/slo.yml
	docker run --rm --entrypoint amtool -v $(PWD)/deploy/alertmanager:/a:ro $(AM_IMAGE) check-config /a/alertmanager.yml
	$(COMPOSE) config -q && echo "compose: OK"

reset: ## return the running stack to baseline
	$(PY) -m pagerbench reset

faults: ## list the fault catalogue with ground truth
	$(PY) -m pagerbench list

detect: ## inject faults and measure detection (FAULTS=all REPS=1 SEED=1)
	$(PY) -m pagerbench run --faults $${FAULTS:-all} --reps $${REPS:-1} --seed $${SEED:-1}

load: ## k6 baseline load (RATE, DURATION env)
	k6 run -e RATE=$${RATE:-20} -e DURATION=$${DURATION:-2m} loadgen/shop.js

bench-load: ## k6 run with JSON summary saved under evidence/
	@mkdir -p evidence
	k6 run -q -e RATE=$${RATE:-20} -e DURATION=$${DURATION:-3m} --summary-export evidence/k6-$${RATE:-20}rps-$$(git rev-parse --short HEAD).json loadgen/shop.js

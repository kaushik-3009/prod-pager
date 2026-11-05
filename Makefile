SHELL := /bin/bash
ARCH ?= $(shell go env GOARCH)
COMPOSE := docker compose -f deploy/compose.yaml
PROM_IMAGE := prom/prometheus:v3.5.0
AM_IMAGE := prom/alertmanager:v0.28.1

.PHONY: test-rules help build image up up-ui down nuke ps mem smoke test-integration test-unit lint typecheck check-config load bench-load

help: ## list targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "%-18s %s\n", $$1, $$2}'

build: ## cross-compile the SUT binary for the Docker VM
	cd sut && CGO_ENABLED=0 GOOS=linux GOARCH=$(ARCH) go build -trimpath -ldflags "-s -w" -o ../bin/sut-linux-$(ARCH) ./cmd/sut

image: build ## build pager-sut:dev from the host-built binary
	docker build -q -t pager-sut:dev -f deploy/sut.Dockerfile bin/

up: image ## start SUT + observability (no Grafana)
	$(COMPOSE) up -d --wait --wait-timeout 180

up-ui: image ## same, plus Grafana on :3000
	$(COMPOSE) --profile ui up -d --wait --wait-timeout 180

down: ## stop and remove containers (keeps volumes)
	$(COMPOSE) --profile ui down

nuke: ## stop and delete all volumes (fresh seed next time)
	$(COMPOSE) --profile ui down -v

ps:
	$(COMPOSE) ps

mem: ## per-container memory snapshot
	@docker stats --no-stream --format 'table {{.Name}}\t{{.MemUsage}}\t{{.CPUPerc}}' | sort

smoke: ## request flow + metrics + trace + logs against the running stack
	python3 tests/integration/smoke.py

test-integration: ## smoke + stop-a-service alert check
	python3 tests/integration/smoke.py --alert

test-unit: ## Go unit tests + alert-rule unit tests
	cd sut && go test -count=1 ./...
	$(MAKE) test-rules

test-rules: ## promtool unit tests for SLO alert rules
	docker run --rm --entrypoint promtool -v $(PWD)/deploy/prometheus:/p:ro -w /p/rules $(PROM_IMAGE) test rules slo_test.yml

lint: ## golangci-lint + config validation
	cd sut && golangci-lint run ./...
	$(MAKE) check-config

typecheck: ## Go vet (Go type-checks at compile time)
	cd sut && go vet ./...

check-config: ## promtool/amtool/compose validation (runs in throwaway containers)
	docker run --rm --entrypoint promtool -v $(PWD)/deploy/prometheus:/p:ro $(PROM_IMAGE) check config /p/prometheus.yml
	docker run --rm --entrypoint promtool -v $(PWD)/deploy/prometheus:/p:ro $(PROM_IMAGE) check rules /p/rules/slo.yml
	docker run --rm --entrypoint amtool -v $(PWD)/deploy/alertmanager:/a:ro $(AM_IMAGE) check-config /a/alertmanager.yml
	$(COMPOSE) config -q && echo "compose: OK"

load: ## k6 baseline load (RATE, DURATION env)
	k6 run -e RATE=$${RATE:-20} -e DURATION=$${DURATION:-2m} loadgen/shop.js

bench-load: ## k6 run with JSON summary saved under evidence/
	@mkdir -p evidence
	k6 run -q -e RATE=$${RATE:-20} -e DURATION=$${DURATION:-3m} --summary-export evidence/k6-$${RATE:-20}rps-$$(git rev-parse --short HEAD).json loadgen/shop.js

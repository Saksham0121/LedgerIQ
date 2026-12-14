COMPOSE := docker compose
DEV     := docker compose -f docker-compose.yml -f docker-compose.dev.yml

.DEFAULT_GOAL := help
.PHONY: help up down build logs ps dev dev-down test migrate migration seed data rules-report sizes

help: ## Show available commands
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-10s %s\n", $$1, $$2}'

up: .env ## Build and start the full stack, wait until healthy (http://localhost)
	$(COMPOSE) up -d --build --wait

down: ## Stop the stack (data volumes are kept)
	$(COMPOSE) down

build: ## Build all images
	$(COMPOSE) build

logs: ## Follow logs from all services
	$(COMPOSE) logs -f --tail=100

ps: ## Show service status
	$(COMPOSE) ps

dev: .env ## Backend with hot reload on :8000; then run `npm run dev` in frontend/
	$(DEV) up -d --build --wait postgres redis api worker worker-llm

dev-down: ## Stop the dev stack
	$(DEV) down

test: .env ## Backend lint + tests (separate test database), frontend lint + build
	$(COMPOSE) run --rm --build test
	cd frontend && npm ci --no-audit --no-fund && npm run lint && npm test && npm run build

migrate: .env ## Apply database migrations
	$(COMPOSE) run --rm --build api alembic upgrade head

migration: .env ## New migration from model changes: make migration m="add x"
	@test -n "$(m)" || { echo 'usage: make migration m="what changed"'; exit 1; }
	$(COMPOSE) run --rm --build --user root -v ./backend/alembic/versions:/app/alembic/versions \
	  api sh -c 'alembic upgrade head && alembic revision --autogenerate -m "$(m)"'

seed: .env ## Create the first admin from ADMIN_EMAIL / ADMIN_PASSWORD
	$(COMPOSE) run --rm api python -m app.seed

data: ## Generate the synthetic company into ./data/synthetic
	mkdir -p data
	$(COMPOSE) run --rm --build --no-deps --user "$$(id -u):$$(id -g)" -v "$(CURDIR)/data:/out" \
	  api python -m app.data_gen --out /out/synthetic

rules-report: ## Catch rate of every rule on the demo company
	$(COMPOSE) run --rm --build --no-deps api python -m app.services.detect.rule_report

sizes: ## Show image sizes
	@docker image ls --format 'table {{.Repository}}:{{.Tag}}\t{{.Size}}' | grep -E 'REPOSITORY|ledgeriq'

.env:
	@echo "Missing .env - run: cp .env.example .env  and change the CHANGE_ME values"; exit 1

COMPOSE := docker compose
DEV     := docker compose -f docker-compose.yml -f docker-compose.dev.yml

.DEFAULT_GOAL := help
.PHONY: help up down build logs ps dev dev-down test sizes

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
	$(DEV) up -d --build --wait postgres redis api worker

dev-down: ## Stop the dev stack
	$(DEV) down

test: ## Backend lint + tests, frontend lint + build
	docker build -q --target dev -t ledgeriq-api:dev backend
	docker run --rm ledgeriq-api:dev sh -c "ruff check . && ruff format --check . && pytest -q"
	cd frontend && npm ci --no-audit --no-fund && npm run lint && npm run build

sizes: ## Show image sizes
	@docker image ls --format 'table {{.Repository}}:{{.Tag}}\t{{.Size}}' | grep -E 'REPOSITORY|ledgeriq'

.env:
	@echo "Missing .env - run: cp .env.example .env  and change the CHANGE_ME values"; exit 1

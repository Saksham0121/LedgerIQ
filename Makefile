COMPOSE := docker compose
DEV     := docker compose -f docker-compose.yml -f docker-compose.dev.yml
PROD    := docker compose -f docker-compose.yml -f docker-compose.prod.yml
# the release make deploy last started, so server commands use the same images
export LEDGERIQ_VERSION ?= $(shell cat .release 2>/dev/null)

.DEFAULT_GOAL := help
.PHONY: help up down build logs ps dev dev-down test migrate migration seed data rules-report sizes \
        deploy tls backup backups backup-copy restore demo-reset

help: ## Show available commands
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-12s %s\n", $$1, $$2}'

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

# --- On the server (docs/deploy.md) ---

deploy: .env ## Server: pull main, build, migrate and restart with HTTPS
	./scripts/deploy.sh

tls: .env ## Server, once: get the Let's Encrypt certificate for DOMAIN (STAGING=1 to try first)
	$(PROD) run --rm certbot 'certbot certonly --webroot -w /var/www/acme -d "$$DOMAIN" \
	  -m "$$ACME_EMAIL" --agree-tos --no-eff-email --non-interactive $(if $(STAGING),--test-cert) \
	  --deploy-hook /hooks/deploy-hook.sh'
	$(PROD) exec web nginx -s reload

backup: .env ## Server: back up the database and files now
	$(PROD) exec backup sh /backup.sh now

backups: .env ## Server: list the backups
	$(PROD) exec backup ls -lh /backups

backup-copy: .env ## Server: copy every backup to ./backups (then copy that folder off the server)
	mkdir -p backups
	$(PROD) cp backup:/backups/. backups/

restore: .env ## Server: make restore at=20261218-020000 (the app is stopped meanwhile)
	@test -n "$(at)" || { echo 'usage: make restore at=STAMP   (STAMP from: make backups)'; exit 1; }
	$(PROD) stop api worker worker-llm demo
	$(PROD) exec backup sh /backup.sh restore "$(at)"
	$(PROD) up -d --wait

demo-reset: .env ## Demo server only: wipe ALL data now and load the analysed demo company
	$(PROD) run --rm demo python -m app.demo reset

.env:
	@echo "Missing .env - run: cp .env.example .env  and change the CHANGE_ME values"; exit 1

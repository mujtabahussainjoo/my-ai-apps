# =============================================================================
# ShopPilot AI — Developer commands
# =============================================================================

.DEFAULT_GOAL := help
SHELL := /bin/bash
COMPOSE := docker compose
COMPOSE_PROD := docker compose -f docker-compose.yml -f docker-compose.prod.yml

.PHONY: help install build up down restart logs ps \
        backend-install backend-dev backend-lint backend-typecheck backend-test backend-migrate \
        frontend-install frontend-dev frontend-lint frontend-build frontend-test \
        seed clean ci

## help: Show this help
help:
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-22s\033[0m %s\n", $$1, $$2}'

## install: Install backend and frontend dependencies
install: backend-install frontend-install

## build: Build all Docker images
build:
	$(COMPOSE) build

## up: Start the full development stack (detached)
up:
	$(COMPOSE) up -d
	@echo "Admin dashboard: http://localhost:$$([ -f .env ] && grep ^FRONTEND_PORT .env | cut -d= -f2 || echo 3000)  |  API: http://localhost:$$([ -f .env ] && grep ^BACKEND_PORT .env | cut -d= -f2 || echo 8000)/api/health"

## down: Stop the stack (keeps volumes)
down:
	$(COMPOSE) down

## restart: Restart the stack
restart:
	$(COMPOSE) restart

## logs: Tail logs from all services
logs:
	$(COMPOSE) logs -f --tail=100

## ps: Show service status
ps:
	$(COMPOSE) ps

## backend-install: Install backend dependencies with uv
backend-install:
	cd backend && uv sync

## backend-dev: Run FastAPI locally (outside Docker)
backend-dev:
	cd backend && uv run uvicorn app.main:app --reload --port 8000

## backend-lint: Ruff lint + format check
backend-lint:
	cd backend && uv run ruff check . && uv run ruff format --check .

## backend-typecheck: MyPy strict type check
backend-typecheck:
	cd backend && uv run mypy app

## backend-test: Pytest suite
backend-test:
	cd backend && uv run pytest

## backend-migrate: Apply Alembic migrations (inside Docker or local DB)
backend-migrate:
	cd backend cd backend && uv run alembic upgrade headcd backend && uv run alembic upgrade head uv run alembic -c database/alembic.ini upgrade head

## frontend-install: Install admin dashboard dependencies
frontend-install:
	cd frontend/admin-dashboard && npm install

## frontend-dev: Run Next.js dev server locally
frontend-dev:
	cd frontend/admin-dashboard && npm run dev

## frontend-lint: ESLint check
frontend-lint:
	cd frontend/admin-dashboard && npm run lint

## frontend-build: Production build
frontend-build:
	cd frontend/admin-dashboard && npm run build

## frontend-test: Vitest unit tests
frontend-test:
	cd frontend/admin-dashboard && npm run test

## seed: Seed development demo data
seed:
	$(COMPOSE) exec backend python -m scripts.seed_dev_data

## clean: Remove local caches and build artifacts
clean:
	rm -rf backend/.pytest_cache backend/.mypy_cache backend/.ruff_cache \
		frontend/admin-dashboard/.next frontend/admin-dashboard/node_modules

.PHONY: lint typecheck test banned-terms check db-up db-down db-bootstrap migrate test-integration

lint:
	uv run ruff check .
	uv run ruff format --check .

typecheck:
	uv run mypy

test:
	uv run pytest -m "not integration"

banned-terms:
	uv run python -m scripts.check_banned_terms

check: lint typecheck test banned-terms

# Database targets read .env when it exists (plain KEY=VALUE lines); CI sets the variables itself.
ifneq (,$(wildcard .env))
include .env
export
endif

db-up:
	docker compose up -d --wait postgres

db-down:
	docker compose down

db-bootstrap:
	uv run python -m scripts.db_bootstrap

migrate:
	uv run alembic upgrade head

test-integration:
	uv run pytest -m integration --no-cov

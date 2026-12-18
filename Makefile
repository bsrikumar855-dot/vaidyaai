.PHONY: lint typecheck test banned-terms check

lint:
	uv run ruff check .
	uv run ruff format --check .

typecheck:
	uv run mypy

test:
	uv run pytest

banned-terms:
	uv run python -m scripts.check_banned_terms

check: lint typecheck test banned-terms

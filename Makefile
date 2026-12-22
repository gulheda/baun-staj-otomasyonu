.PHONY: test lint format web

test:
	uv run pytest -q

lint:
	uv run ruff check .

format:
	uv run ruff format src tests

web:
	DEBUG=$${DEBUG:-1} uv run python web/manage.py runserver

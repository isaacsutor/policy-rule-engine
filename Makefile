.PHONY: install dev up down migrate seed test lint format

install:
	python -m pip install -e '.[dev]'

dev:
	uvicorn app.main:app --reload

up:
	docker compose up --build

down:
	docker compose down

migrate:
	alembic upgrade head

seed:
	python -m scripts.seed

test:
	pytest -q

lint:
	ruff check .

format:
	ruff format .

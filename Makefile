.PHONY: install dev up down migrate seed test adk-smoke lint format

install:
	python -m pip install -e '.[dev,adk]'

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

adk-smoke:
	python -m scripts.run_adk_smoke

lint:
	ruff check .

format:
	ruff format .

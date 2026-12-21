.PHONY: up down logs seed test lint migrate

up:
	docker compose -f infra/docker-compose.yml up -d

down:
	docker compose -f infra/docker-compose.yml down

logs:
	docker compose -f infra/docker-compose.yml logs -f

migrate:
	alembic -c services/common/alembic.ini upgrade head

seed:
	python -m data.generators.seed_all

test:
	pytest

lint:
	ruff check .

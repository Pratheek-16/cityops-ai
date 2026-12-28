.PHONY: up down logs seed test lint migrate create-admin

up:
	docker compose --env-file .env -f infra/docker-compose.yml up -d

down:
	docker compose --env-file .env -f infra/docker-compose.yml down

logs:
	docker compose --env-file .env -f infra/docker-compose.yml logs -f

migrate:
	alembic -c services/common/alembic.ini upgrade head

seed:
	python -m data.generators.seed_all

create-admin:
	python -m services.cli create-user --email $${ADMIN_EMAIL:-admin@cityops.local} --role Admin

test:
	pytest

lint:
	ruff check .

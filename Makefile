.PHONY: dev docker-build up down logs smoke

dev:
	uv run uvicorn enterprise_agentic_ai_platform.api.app:create_app --factory --reload --port 8000

docker-build:
	docker build --build-arg UV_VERSION=$$(cat .uv-version) -t enterprise-agentic-ai-platform:0.2.0 .

up:
	UV_VERSION=$$(cat .uv-version) docker compose up --build -d

down:
	UV_VERSION=$$(cat .uv-version) docker compose down

logs:
	UV_VERSION=$$(cat .uv-version) docker compose logs -f api

smoke:
	bash scripts/smoke-test.sh
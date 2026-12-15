PYTHON ?= python3
TEST_COMPOSE = docker compose -p api-rest-db-test -f docker-compose.test.yml
E2E_COMPOSE = docker compose -p api-rest-e2e -f docker-compose.e2e.yml

.PHONY: test-db test-api test-playwright test-selenium report
test-db:
	@set -eu; \
	if [ -z "$${DATABASE_URL_TEST:-}" ]; then \
		echo "DATABASE_URL_TEST é obrigatória; defina a URL do banco isolado de teste." >&2; \
		exit 2; \
	fi; \
	trap '$(TEST_COMPOSE) down' EXIT; \
	$(TEST_COMPOSE) up -d --wait postgres_test redis_test; \
	REDIS_URL_TEST="$${REDIS_URL_TEST:-redis://127.0.0.1:56379/0}" \
		$(PYTHON) -m pytest -q tests/db

define run_e2e
	@set -eu; \
	if [ ! -f .env ]; then \
		echo "Arquivo .env ausente; copie .env.example e configure os valores de teste." >&2; \
		exit 2; \
	fi; \
	set -a; . ./.env; set +a; \
	export E2E_BASE_URL="$${E2E_BASE_URL:-http://127.0.0.1:53000}"; \
	export API_BASE_URL="$${API_BASE_URL:-http://127.0.0.1:58000}"; \
	: "$${E2E_DATABASE_URL:?Defina E2E_DATABASE_URL para o banco isolado no .env}"; \
	: "$${E2E_REDIS_URL:?Defina E2E_REDIS_URL para o Redis isolado no .env}"; \
	: "$${E2E_TEST_EMAIL:?Defina E2E_TEST_EMAIL no .env}"; \
	: "$${E2E_TEST_PASSWORD:?Defina E2E_TEST_PASSWORD no .env}"; \
	trap '$(E2E_COMPOSE) down' EXIT; \
	$(E2E_COMPOSE) up -d --wait; \
	mkdir -p reports/html; \
	$(PYTHON) -m pytest $(1) --self-contained-html --html=$(2)
endef

test-api:
	$(call run_e2e,tests_e2e/test_api.py,reports/html/api.html)

test-playwright:
	$(call run_e2e,tests_e2e/test_playwright.py,reports/html/playwright.html)

test-selenium:
	$(call run_e2e,tests_e2e/test_selenium.py,reports/html/selenium.html)

report:
	$(call run_e2e,tests_e2e,reports/html/relatorio.html)

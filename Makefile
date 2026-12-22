PYTHON ?= .venv/bin/python
PYTEST = $(PYTHON) -m pytest -q

.PHONY: test coverage
test:
	$(PYTEST)

coverage:
	$(PYTEST) --cov --cov-report=term-missing --cov-report=html --cov-report=xml

.PHONY: test-unit test-integration test-q
test-unit:
	$(PYTEST) tests/unit

test-integration:
	$(PYTEST) tests/integration

test-q:
	$(PYTEST) -m q

.PHONY: test-api
test-api:
	$(PYTEST) tests/unit/api tests/integration/api

.PHONY: test-frontend
test-frontend:
	npm --prefix frontend test

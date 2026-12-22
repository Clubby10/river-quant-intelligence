PYTHON ?= .venv/bin/python
PYTEST = $(PYTHON) -m pytest -q

.PHONY: test coverage
test:
	$(PYTEST)

coverage:
	COVERAGE_CORE=ctrace $(PYTEST) --cov --cov-report=term-missing --cov-report=html --cov-report=xml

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

.PHONY: test-system test-e2e
test-system:
	$(PYTEST) -m "system and not browser" tests/system

test-e2e:
	$(PYTEST) -m browser tests/system

.PHONY: test-performance
test-performance:
	mkdir -p .benchmarks
	$(PYTEST) -m performance tests/performance --benchmark-json=.benchmarks/latest.json
	$(PYTHON) tests/performance/summary.py .benchmarks/latest.json

PYTHON ?= .venv/bin/python
PYTEST = $(PYTHON) -m pytest -q
CORE = -m "not q and not pykx and not system and not performance"

# Vite permits only one supervised dashboard per checkout.
.NOTPARALLEL:

.PHONY: test test-core test-unit test-integration test-q test-api test-frontend
.PHONY: test-system test-e2e test-all test-performance coverage coverage-core

test:
	$(PYTEST)

test-core:
	$(PYTEST) $(CORE)

coverage-core: PYTEST += $(CORE)
coverage-core: coverage

coverage:
	COVERAGE_CORE=ctrace $(PYTEST) --cov --cov-report=term-missing --cov-report=html --cov-report=xml

test-unit:
	$(PYTEST) tests/unit

test-integration:
	$(PYTEST) tests/integration

test-q:
	$(PYTEST) -m q

test-api:
	$(PYTEST) tests/unit/api tests/integration/api

test-frontend:
	npm --prefix frontend test

test-system:
	$(PYTEST) -m "system and not browser" tests/system

test-e2e:
	$(PYTEST) -m browser tests/system

test-performance:
	mkdir -p .benchmarks
	$(PYTEST) -m performance tests/performance --benchmark-json=.benchmarks/latest.json
	$(PYTHON) tests/performance/summary.py .benchmarks/latest.json

test-all: test test-frontend test-system test-e2e

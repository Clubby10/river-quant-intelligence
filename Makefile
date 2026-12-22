PYTHON ?= .venv/bin/python
PYTEST = $(PYTHON) -m pytest -q

.PHONY: test coverage
test:
	$(PYTEST)

coverage:
	$(PYTEST) --cov --cov-report=term-missing --cov-report=html --cov-report=xml

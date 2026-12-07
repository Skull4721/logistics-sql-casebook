# make install | db-up | build | run Q=18 | list | test | lint | perf | catalog
PYTHON ?= python
Q ?= 1
FORMAT ?= text

.PHONY: install db-up db-down build list run test lint perf catalog clean

install:
	$(PYTHON) -m pip install -r requirements-dev.txt

db-up:
	docker compose up -d --wait

db-down:
	docker compose down

build:
	$(PYTHON) -m casebook build --seed 42

list:
	$(PYTHON) -m casebook list

run:
	$(PYTHON) -m casebook run $(Q) --format $(FORMAT)

catalog:
	$(PYTHON) -m casebook catalog

test:
	$(PYTHON) -m pytest --cov

lint:
	$(PYTHON) -m ruff check .
	$(PYTHON) -m ruff format --check .
	$(PYTHON) -m sqlfluff lint sql/

perf:
	$(PYTHON) -m casebook perf --runs 3

clean:
	rm -rf .pytest_cache .ruff_cache .coverage htmlcov
	find . -name __pycache__ -type d -prune -exec rm -rf {} +

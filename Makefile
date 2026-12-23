# "make" sets everything up and runs every check on sample data.
# "make -j4" does the same with checks side by side.
.PHONY: all setup check text python match web web-lint web-test web-e2e

all: check

setup: .venv/ready web/node_modules/ready

.venv/ready: pyproject.toml uv.lock
	uv sync --locked
	@touch $@

web/node_modules/ready: web/package-lock.json
	cd web && npm ci --no-fund
	@touch $@

check: text python match web

text: .venv/ready
	uv run python -m tools.write_docs --check
	uv run python -m tools.check_text

python: .venv/ready
	uv run ruff format --check .
	uv run ruff check .
	uv run mypy
	uv run pytest -q -n auto

# Both engines must give the same answers on random books. Use BOOKS=500 for a longer run.
BOOKS ?= 60
match: .venv/ready web/node_modules/ready
	uv run python -m tools.compare_engines --books $(BOOKS)

web: web-lint web-test web-e2e

web-lint: web/node_modules/ready
	cd web && npm run lint

web-test: web/node_modules/ready
	cd web && npm test

web-e2e: web/node_modules/ready
	cd web && npm run build && npm run e2e -- --trace off

# Linux/macOS developer shortcuts. Windows can use scripts/setup.bat and the
# commands in README.md; these targets intentionally do not require Docker.
PYTHON ?= python3
VENV ?= $(CURDIR)/.venv
PY := $(VENV)/bin/python
UV := $(VENV)/bin/uv

.PHONY: install test test-backend test-frontend lint typecheck build dist check check-lock check-contracts lock dev-api dev-web demo-session

install:
	$(PYTHON) -m venv "$(VENV)"
	"$(PY)" -m pip install --no-deps -r backend/requirements-dev.txt
	"$(PY)" -m pip install --no-deps -e backend
	"$(PY)" -m pip check
	cd frontend && npm ci

test: test-backend test-frontend

test-backend:
	cd backend && "$(PY)" -m pytest --cov=atos --cov-report=term-missing --cov-fail-under=80

test-frontend:
	cd frontend && npm test

lint:
	cd backend && "$(VENV)/bin/ruff" check . && "$(VENV)/bin/ruff" format --check .

typecheck:
	cd backend && "$(VENV)/bin/mypy" atos

build:
	cd frontend && npm run build

dist:
	cd backend && "$(PY)" -m build

check: check-lock check-contracts lint typecheck test build

# The frontend's generated API contract must match the live OpenAPI schema.
# A stale contract means a server-side rename that TypeScript cannot see.
check-contracts:
	"$(PY)" scripts/gen_api_contracts.py --check

# Regenerate frontend/src/contracts.ts after any API shape change.
contracts:
	"$(PY)" scripts/gen_api_contracts.py

check-lock:
	@set -eu; cd backend; tmp=$$(mktemp -d); trap 'rm -rf "$$tmp"' EXIT; \
		"$(UV)" lock --check --offline; \
		"$(UV)" export --locked --offline --no-header --no-emit-project > "$$tmp/runtime.txt"; \
		"$(UV)" export --locked --offline --no-header --no-emit-project --extra dev > "$$tmp/dev.txt"; \
		diff -u requirements.txt "$$tmp/runtime.txt"; \
		diff -u requirements-dev.txt "$$tmp/dev.txt"

# After editing pyproject.toml, update the cross-platform lock and both pip exports.
lock:
	cd backend && "$(UV)" lock
	cd backend && "$(UV)" export --locked --no-header --no-emit-project -o requirements.txt
	cd backend && "$(UV)" export --locked --no-header --no-emit-project --extra dev -o requirements-dev.txt

# Offline end-to-end research demo: import -> validate -> strategy -> fills ->
# persisted report -> export, in an isolated temporary database. Uses the
# labelled deterministic fixture, so nothing here is a live-data or
# profitability claim. Point --dataset-id at a verified import for real work.
demo-session:
	cd backend && "$(PY)" -m atos.research.demo

dev-api:
	cd backend && "$(VENV)/bin/uvicorn" atos.main:app --reload --host 127.0.0.1 --no-access-log

dev-web:
	cd frontend && npm run dev

.PHONY: video-tools
video-tools:
	"$(PY)" -m pip install --no-deps yt-dlp==2026.12.12

SHELL := /bin/bash

.PHONY: help setup backend frontend test verify run

help: ## Show available targets
	@echo "DnD LLM Game — development targets"
	@echo ""
	@echo "  make run        Launch backend + frontend together (Ctrl-C stops both)"
	@echo "  make setup      Install backend (uv sync) and frontend (npm install) deps"
	@echo "  make backend    Start the FastAPI backend only"
	@echo "  make frontend   Start the Vite frontend only"
	@echo "  make test       Run the full backend test suite (uv run pytest)"
	@echo "  make verify     Run verification suite (uv run pytest backend/tests/verification)"

setup:
	uv sync
	cd frontend && npm install

backend:
	uv run backend

frontend:
	cd frontend && npm run dev

test:
	uv run pytest

verify:
	uv run pytest backend/tests/verification

run:
	uv run python scripts/dev.py

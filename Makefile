# Meridian Operations Agent - developer commands
# Works with GNU make on Linux/macOS/Git-Bash. Python venv: .venv (created by `make setup`).

SHELL := /bin/bash
PY    := $(if $(wildcard .venv/Scripts/python.exe),.venv/Scripts/python.exe,.venv/bin/python)
export PYTHONPATH := $(CURDIR):$(CURDIR)/backend

.PHONY: help setup seed ingest backend frontend frontend-install test lint format docker docker-down demo demo-failure smoke mcp terraform-validate clean

help:
	@echo "make setup            create venv + install backend deps + copy .env"
	@echo "make seed             load sample data into the database"
	@echo "make ingest           index the knowledge base into the vector store"
	@echo "make backend          run FastAPI on :8002 (reload)"
	@echo "make frontend         run Next.js on :3002"
	@echo "make test             pytest (offline, no keys needed)"
	@echo "make lint / format    ruff"
	@echo "make docker           docker compose up --build"
	@echo "make demo             run one lead through the LangGraph in the terminal (pauses for approval)"
	@echo "make demo-failure FAULT=crm_unavailable   demonstrate retry / fallback / manual intervention"
	@echo "make smoke            smoke test against BASE_URL (default http://localhost:8002)"
	@echo "make terraform-validate   fmt + validate deployment/{aws,azure,gcp}"

setup:
	@test -d .venv || uv venv .venv --python 3.12 || python -m venv .venv
	uv pip install -r requirements.txt --python $(PY) || $(PY) -m pip install -r requirements.txt
	@test -f .env || cp .env.example .env
	@echo "done - edit .env then: make seed && make backend"

seed:
	$(PY) scripts/seed.py

ingest:
	$(PY) scripts/ingest.py

backend:
	$(PY) -m uvicorn app.main:app --reload --port 8002 --app-dir backend

frontend-install:
	cd frontend && npm install

frontend:
	cd frontend && npm run dev

test:
	$(PY) -m pytest -q

lint:
	$(PY) -m ruff check .
	cd frontend && npm run lint

format:
	$(PY) -m ruff format .
	$(PY) -m ruff check --fix .

docker:
	docker compose up --build

docker-down:
	docker compose down

demo:
	$(PY) scripts/run_demo.py $(ARGS)

demo-failure:
	$(PY) scripts/simulate_failure.py $(or $(FAULT),crm_unavailable)

smoke:
	BASE_URL=$${BASE_URL:-http://localhost:8002} $(PY) scripts/smoke_test.py

mcp:
	$(PY) -m integrations.mcp.client_example

terraform-validate:
	@for d in deployment/aws deployment/azure deployment/gcp; do \
	  if [ -d $$d ]; then \
	    echo "== $$d"; terraform -chdir=$$d fmt -check -recursive || exit 1; \
	    terraform -chdir=$$d init -backend=false -input=false >/dev/null && terraform -chdir=$$d validate || exit 1; \
	  fi; done

clean:
	rm -rf data/*.db .pytest_cache .ruff_cache

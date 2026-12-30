# make help - one-word commands for the whole platform (Linux, macOS, WSL; on Windows use the commands inside)
CODE = shared scripts tests mlops orchestration agents .github/scripts src/reporting/amex_feeds.py $(wildcard [01][0-9]_Problem*/src) $(wildcard [01][0-9]_Problem*/tests)
SUITES = tests shared/tests $(wildcard [01][0-9]_Problem*/tests)
.PHONY: help install ops lint format test generated check up down smoke k8s-validate register pipeline-plan monitor agent reports site fingerprints clean

help:            ## list the commands
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk 'BEGIN {FS=":.*## "}; {printf "  \033[36m%-15s\033[0m %s\n", $$1, $$2}'

install:         ## dev/CI dependencies + shared/ in editable mode
	pip install -r requirements-dev.txt
	pip install -e . --no-deps

ops:             ## operations layer (MLflow, Prefect, MCP) and git hooks
	pip install -r requirements-ops.txt pre-commit && pre-commit install

lint:            ## black, isort, flake8, mypy (as CI)
	black --check $(CODE)
	isort --check-only $(CODE)
	flake8 $(CODE)
	mypy

format:          ## auto-format the code
	black $(CODE)
	isort $(CODE)

test:            ## every test suite, each in its own session (each Problem's conftest loads its own service)
	@set -e; for s in $(SUITES); do echo "== $$s"; python -m pytest -o addopts="" -q $$s; done

generated:       ## every generated file is current; no local paths
	python scripts/gen_platform.py --check
	python scripts/sync_gateway.py --check
	python scripts/fingerprint_artifacts.py --check
	python scripts/build_architecture.py --check
	python scripts/build_exec_reports.py --check
	python scripts/build_governance.py --check
	python scripts/build_site.py --check
	python scripts/sanitize_paths.py --check
	python scripts/check_report_consistency.py --check
	python scripts/check_notebook_syntax.py .

check: lint test generated ## everything CI runs on Python code

up:              ## 14 APIs (8000-8014) + Prometheus (9090) + Alertmanager (9093) + Grafana (3000)
	docker compose up -d --build

down:            ## stop the local stack
	docker compose down

smoke:           ## smoke test one service: make smoke SVC=p05 PORT=8002
	python scripts/smoke_test.py --service $(SVC) --url http://127.0.0.1:$(PORT) --key $$API_KEY

k8s-validate:    ## render and validate the Kubernetes manifests
	for o in base overlays/staging overlays/production; do kubectl kustomize deploy/k8s/$$o | kubeconform -strict -summary -kubernetes-version 1.31.0 -; done

register:        ## register the three committed real models in MLflow (local SQLite registry)
	python mlops/register_model.py

pipeline-plan:   ## show the 73-notebook run order (Prefect flow)
	python orchestration/pipeline_flow.py --plan

monitor:         ## schedule the monthly monitoring notebooks (12, 23) with Prefect - keeps running
	python orchestration/pipeline_flow.py --serve-monitoring

agent:           ## start the MCP server for AI agents (stdio)
	python agents/mcp_server.py

reports:         ## rebuild the executive report packs, governance pack and config from the saved results
	python scripts/build_exec_reports.py
	python scripts/build_governance.py

site:            ## refresh generated files: platform, site pages, README block, architecture
	python scripts/gen_platform.py
	python scripts/build_architecture.py --png
	python scripts/build_site.py

fingerprints:    ## re-fingerprint the committed artifacts (only after reviewing a changed model or policy)
	python scripts/fingerprint_artifacts.py

clean:           ## remove local run outputs
	rm -rf orchestration/runs mlops/mlruns mlops/mlflow.db .pytest_cache .mypy_cache

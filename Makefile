PY        ?= backend/.venv/bin/python
PIP       ?= backend/.venv/bin/pip
# recipes cd into backend/, so resolve PY once; also works when PY is an absolute path
PYBIN     := $(abspath $(PY))
RAW_FILES := X_train_transactions.csv X_test_transactions.csv y_train_labels.csv y_pred_template.csv

API_HOST  ?= 127.0.0.1
API_PORT  ?= 8000

.PHONY: help venv init data pipeline calibrate experiments stress notebook verify reproduce api openapi test lint up down docker-verify demo-live

help:
	@echo "venv        create backend/.venv and install pinned deps"
	@echo "init        create .env with a fresh SATIM_PAN_SECRET (never overwrites)"
	@echo "data        check that the 4 official CSVs are in data/raw/ (they are not in git)"
	@echo "pipeline    run the full anomaly pipeline -> outputs/y_pred_anomalies.csv"
	@echo "calibrate   recompute the FPR-controlled threshold S* (prints; does not edit config)"
	@echo "experiments run E2-E8 + challengers B0/E6/E7/E9 under the fixed protocol -> outputs/reports/experiments.md"
	@echo "stress      run stress tests -> outputs/reports/stress.md"
	@echo "notebook    execute the model report notebook -> outputs/reports/ (committed copy stays output-free)"
	@echo "verify      re-run into a temp dir and compare the CSV SHA-256"
	@echo "reproduce   init + data + pipeline + verify"
	@echo "api         serve the REST API on http://$(API_HOST):$(API_PORT)/api/v1 (docs: /api/v1/docs)"
	@echo "openapi     regenerate frontend/openapi.json from the API schemas"
	@echo "up          docker compose: pipeline, API and dashboard on http://localhost:8080"
	@echo "down        stop the containers (data volumes are kept)"
	@echo "docker-verify  re-run the pipeline inside Docker and compare the CSV SHA-256"
	@echo "demo-live   play test days through the live API (FROM=, TO=, SPEED=; API must be running)"
	@echo "test / lint"

venv:
	python3 -m venv backend/.venv
	$(PIP) install -q -r backend/requirements-dev.txt

init:
	@test -f .env || (cp .env.example .env && \
	  sed -i.bak "s/^SATIM_PAN_SECRET=.*/SATIM_PAN_SECRET=$$($(PY) -c 'import secrets;print(secrets.token_hex(32))')/" .env && \
	  rm -f .env.bak && echo "created .env")

data:
	@for f in $(RAW_FILES); do \
	  test -f data/raw/$$f || { echo "missing data/raw/$$f - place the 4 official files in data/raw/ (see README)"; exit 1; }; \
	done
	@echo "data/raw ready"

pipeline:
	cd backend && "$(PYBIN)" -m satim.pipeline run

calibrate:
	cd backend && "$(PYBIN)" -m satim.pipeline calibrate

experiments:
	cd backend && "$(PYBIN)" -m satim.pipeline experiments

stress:
	cd backend && "$(PYBIN)" -m satim.pipeline stress

verify:
	cd backend && "$(PYBIN)" -m satim.pipeline verify

reproduce: init data pipeline verify

# The python3 kernel launches a bare `python`: put the venv first on PATH so it is the one used.
notebook:
	PATH="$(CURDIR)/backend/.venv/bin:$$PATH" "$(PYBIN)" -m jupyter nbconvert --to notebook --execute --ExecutePreprocessor.timeout=900 \
	  --output-dir outputs/reports notebooks/01-anomaly-model-report.ipynb

api:
	cd backend && "$(PYBIN)" -m uvicorn --factory satim.api.main:create_app --host $(API_HOST) --port $(API_PORT)

openapi:
	cd backend && "$(PYBIN)" -m satim.api.openapi ../frontend/openapi.json

test:
	cd backend && "$(PYBIN)" -m pytest

lint:
	cd backend && "$(PYBIN)" -m ruff check satim tests && "$(PYBIN)" -m ruff format --check satim tests
	cd backend && "$(PYBIN)" -m ruff check --extend-ignore E501 ../notebooks

up:
	docker compose up --build -d
	@echo "dashboard: http://localhost:8080   API docs: http://localhost:8000/api/v1/docs"

down:
	docker compose down

docker-verify:
	docker compose run --rm verify

FROM  ?= 2026-10-25
TO    ?= 2026-10-27
SPEED ?= 720
demo-live:
	cd backend && "$(PYBIN)" -m satim.live.replay --file ../data/raw/X_test_transactions.csv --from $(FROM) --to $(TO) --speed $(SPEED)

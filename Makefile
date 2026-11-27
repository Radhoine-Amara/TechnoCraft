PY        ?= backend/.venv/bin/python
PIP       ?= backend/.venv/bin/pip
RAW_FILES := X_train_transactions.csv X_test_transactions.csv y_train_labels.csv y_pred_template.csv

.PHONY: help venv init data pipeline calibrate experiments stress notebook verify reproduce test lint

help:
	@echo "venv        create backend/.venv and install pinned deps"
	@echo "init        create .env with a fresh SATIM_PAN_SECRET (never overwrites)"
	@echo "data        check that the 4 official CSVs are in data/raw/ (they are not in git)"
	@echo "pipeline    run the full anomaly pipeline -> outputs/y_pred_anomalies.csv"
	@echo "calibrate   recompute the FPR-controlled threshold S* (prints; does not edit config)"
	@echo "experiments run E1-E7 under the fixed protocol -> outputs/reports/experiments.md"
	@echo "stress      run stress tests -> outputs/reports/stress.md"
	@echo "notebook    execute the model report notebook -> outputs/reports/ (committed copy stays output-free)"
	@echo "verify      re-run into a temp dir and compare the CSV SHA-256"
	@echo "reproduce   init + data + pipeline + verify"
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
	cd backend && ../$(PY) -m satim.pipeline run

calibrate:
	cd backend && ../$(PY) -m satim.pipeline calibrate

experiments:
	cd backend && ../$(PY) -m satim.pipeline experiments

stress:
	cd backend && ../$(PY) -m satim.pipeline stress

verify:
	cd backend && ../$(PY) -m satim.pipeline verify

reproduce: init data pipeline verify

# The python3 kernel launches a bare `python`: put the venv first on PATH so it is the one used.
notebook:
	PATH="$(CURDIR)/backend/.venv/bin:$$PATH" $(PY) -m jupyter nbconvert --to notebook --execute --ExecutePreprocessor.timeout=900 \
	  --output-dir outputs/reports notebooks/01-anomaly-model-report.ipynb

test:
	cd backend && ../$(PY) -m pytest

lint:
	cd backend && ../$(PY) -m ruff check satim tests && ../$(PY) -m ruff format --check satim tests
	cd backend && ../$(PY) -m ruff check --extend-ignore E501 ../notebooks

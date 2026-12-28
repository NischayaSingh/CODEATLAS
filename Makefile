export PYTHONPATH := $(CURDIR)/backend
PY=.venv/bin/python
setup:
	uv venv --allow-existing --python 3.12 .venv
	uv pip install --python $(PY) -e 'backend[dev]'
	cd frontend && npm ci
api:
	$(PY) -c 'import json;from codeatlas.api import app;print(json.dumps(app.openapi(),indent=2))' > frontend/openapi.json
	cd frontend && npm run generate
dev:
	@bash scripts/dev.sh
check: api
	.venv/bin/ruff check backend
	.venv/bin/ruff format --check backend
	$(PY) -m pytest -q backend/tests
	cd frontend && npx prettier --check src && npm run build
demo:
	@test -d demo/flask/.git || git clone --depth 30 https://github.com/pallets/flask demo/flask
	@test -d demo/carddemo/.git || git clone --depth 1 https://github.com/aws-samples/aws-mainframe-modernization-carddemo demo/carddemo
	@test -d demo/django/.git || git clone --depth 1 https://github.com/django/django demo/django
	@test -d demo/healthchecks/.git || git clone --depth 1 https://github.com/healthchecks/healthchecks.git demo/healthchecks
	$(PY) -u scripts/seed.py
.PHONY: setup api dev check demo
.PHONY: acceptance
acceptance:
	$(PY) scripts/acceptance.py
.PHONY: repair-demo
repair-demo:
	$(PY) scripts/repair_demo.py
.PHONY: benchmark
benchmark:
	$(PY) scripts/benchmark.py

# One changed character, and the test that notices. AI=1 asks the model first.
.PHONY: ai boundary-demo
ai:
	uv pip install --python $(PY) -e 'backend[ai]'
boundary-demo:
	$(PY) scripts/boundary_demo.py $(if $(AI),--ai --record docs/boundary-run.json)

# What GitHub Copilot needs to answer in Ask AI and AI Impact. Sign in on the page after.
.PHONY: copilot dev-copilot
copilot:
	uv pip install --python $(PY) -e 'backend[copilot]'
	$(PY) -m copilot download-runtime
dev-copilot: copilot
	@bash scripts/dev.sh

# The GitHub App that people sign in with on the hosted copy. See docs/HOSTING.md.
SITE ?= https://codeatlas-navy.vercel.app
.PHONY: github-app
github-app:
	$(PY) scripts/github_app.py $(SITE)

.PHONY: dev-ai verify-ai trace-demo
dev-ai:
	@bash scripts/local-ai.sh
verify-ai:
	@bash scripts/local-ai.sh verify
trace-demo:
	cd demo/transactions && CODEATLAS_DATA="$(CURDIR)/.codeatlas" ../../$(PY) -m codeatlas.cli trace -- python trace_demo.py

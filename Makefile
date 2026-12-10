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

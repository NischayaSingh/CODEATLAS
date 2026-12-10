# CodeAtlas

A local source atlas for exploring repository structure, dependencies and control flow.

## Run locally

Install uv, Node 20.19+ and Git. From the project directory run:

    make setup
    make demo
    make dev

Open http://localhost:5173. Run the CI checks with `make check`. Docker Compose definitions are also included.

## Index and evaluate

    PYTHONPATH=backend .venv/bin/codeatlas index /path/to/repo
    PYTHONPATH=backend .venv/bin/codeatlas eval backend/tests/fixtures/py_golden

The index is stored in .codeatlas/atlas.sqlite. CODEATLAS_DATA overrides the directory. The golden evaluator compares all emitted resolved, non-containment relationships against a hand-authored set and checks expected dynamic calls separately. Scores describe fixture coverage. Read PROGRESS.md for verified scope.

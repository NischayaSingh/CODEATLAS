# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

CodeAtlas reads source code (Python, TypeScript/JavaScript, Solidity, Java, COBOL/JCL, FORTRAN) statically into one graph, stores it in SQLite, and serves diagrams, change reports and answers from that graph to a React app. Source is read, never executed. The same backend also runs hosted on Vercel with per-visitor storage.

## Commands

Setup needs uv, Node 20.19+ and Git. The Makefile exports `PYTHONPATH=backend`; set it yourself outside `make`.

```bash
make setup        # .venv (Python 3.12) with backend[dev], and npm ci in frontend/
make demo         # clone flask/carddemo/django/healthchecks into demo/ and index all demos (scripts/seed.py)
make dev          # scripts/dev.sh: uvicorn --reload on :8000 with CODEATLAS_ENABLE_WORKSPACE=1, Vite on :5173
                  # ports: CODEATLAS_PORT, VITE_PORT. Vite proxies /api/* to the backend, stripping the /api prefix
make check        # what CI runs: make api, ruff check, ruff format --check, pytest, prettier --check, tsc --noEmit + vite build
make api          # regenerate frontend/openapi.json and frontend/src/api/schema.ts from the FastAPI app
```

Tests (backend: ~200 tests, ~10 s; frontend: node:test, not run by `make check`):

```bash
PYTHONPATH=backend .venv/bin/python -m pytest -q backend/tests
PYTHONPATH=backend .venv/bin/python -m pytest -q backend/tests/test_drafts.py -k name
cd frontend && node --test tests/*.test.mjs
```

Lint/format: `.venv/bin/ruff check backend`, `.venv/bin/ruff format backend`, `cd frontend && npx prettier --write src`. Ruff excludes `tests/fixtures` and `codeatlas/samples`.

CLI (`backend/codeatlas/cli.py`): `codeatlas index PATH`, `codeatlas eval FIXTURE` (scores against `expected_edges.json`), `codeatlas diff PATH --base A --head B [--markdown]` (Guardian report), `codeatlas baseline PATH [--approve]` (structure against the agreed `.codeatlas-baseline.json`), `codeatlas trace -- <cmd>` (records Python runtime calls; executes the program). `codeatlas-mcp REPO_ID` is a stdio MCP server. Run them as `PYTHONPATH=backend .venv/bin/codeatlas ...`. The local index is `.codeatlas/atlas.sqlite`; `CODEATLAS_DATA` overrides the directory.

Other targets: `make acceptance` (after `make demo`), `make benchmark`, `make dev-ai` / `make verify-ai` (local llama.cpp model), `make trace-demo`, `make ai` (installs LiteLLM, for Groq and others), `make boundary-demo` (`AI=1` asks the model that is set up). `scripts/accuracy.py` and `scripts/regressions.py` download benchmark projects and write the saved scores in `backend/codeatlas/accuracy/*.json` that the Trust view shows. `scripts/deletion_accuracy.py` deletes random code in copies of nine large projects, loads every file, runs the tests of CodeAtlas and networkx, and scores the static analysis against that, without a model. `scripts/edit_accuracy.py --ai` and `scripts/repair_accuracy.py` measure **Detect impact with AI** and **Fix with AI** the same way (they ask the model that is set up; answers are kept in `scripts/edit_accuracy/`, so scoring again costs nothing). `scripts/mistake_accuracy.py` plants small mistakes in copies of CodeAtlas and networkx and learns the risk score from what their tests notice (`--learn` only learns again, from the kept results). `scripts/cobol_accuracy.py` does the same for COBOL (`--run` needs GnuCOBOL; `cobol_jobs.py` runs copies of CardDemo's batch jobs) and writes the `cobol` part of `accuracy/planted.json`; `analysis/handed.py` finds who reads the files a COBOL program writes. `--most` limits the questions of `edit_accuracy.py`, and `edit_accuracy/large.py` has the edits to networkx and CodeAtlas, `libraries.py` those to SQLAlchemy, Pygments and the Hugging Face Hub client. The lending project and those large ones are held back: never improve a prompt by reading answers about them.

## Rules CI enforces

- **API changes need the client regenerated.** CI runs `make check` and then `git diff --exit-code frontend/openapi.json frontend/src/api/schema.ts`. After changing an endpoint or response model, run `make api` and commit both files. The frontend calls the backend only through `frontend/src/lib/client.ts` (`openapi-fetch` typed by `schema.ts`, base URL `/api`), so tsc catches drift.
- Ruff (rules E4, E7, E9, F, I) and ruff format on `backend/`; prettier and `tsc --noEmit` on `frontend/src`.
- `.github/workflows/` also runs Guardian on every PR (`codeatlas diff` of base vs head, posted as a PR comment), using layer rules from `.codeatlas.yml` `forbid`.

## Architecture

Pipeline: parsers → resolver → type inference → grouping/metrics → SQLite → FastAPI → React. `docs/ARCHITECTURE.md` has the full description, also of the risk score.

### Graph model
`backend/codeatlas/models.py` feeds every view, answer and export. Node ids look like `{kind}:{lang}:{path}#{qualname}` (built by `symbol()`). Edges have a `kind` (CALLS, IMPORTS, INHERITS, READS, WRITES, ROUTES_TO, REFERS_TO, HTTP_CALLS, PERFORMS, COPIES, …), a confidence, a `resolution` (exact, import, heuristic, unresolved, runtime, git) and `evidence` (path, line, snippet). Keep evidence on every edge: it is what lets diagrams, answers and the editor point at the same line. A function passed as a value is `REFERS_TO`, not `CALLS`; impact follows both. `Graph` also carries the full `sources` text, so a stored graph can be read again without the files.

### Indexing (`codeatlas/indexing/`)
- `engine.py` is the core (~1,900 lines). `index(root, persist=True, given=None, passing=())` selects files (Git-known or not ignored; skips symlinks escaping the root; `aside.py` decodes every encoding, and keeps the names in files that stay out of the graph, such as those over 1 MB or in `build`), parses, resolves names through aliases/re-exports/bases (`offered_by` follows `import *` through packages), and builds edges. `given=graph` indexes in-memory sources without touching disk (used by AI Impact drafts and hosted re-reads). Parses are cached in the SQLite `parsed` table keyed by content hash, and run in a process pool above 40 files (not on Vercel).
- **The Python parser lives in `engine.py`** (`parse_python`), not in `adapters/`. `ADAPTERS = registry(parse_python)`.
- `engine.VERSION` (e.g. `"v25"`): bump it whenever parsing or resolution output changes, then run `PYTHONPATH=backend .venv/bin/python scripts/samples.py maps`, which remakes the ready-made maps of the large samples (`test_past.py` fails otherwise). On load, a graph with an older version is re-indexed (locally only when workspace access is on; hosted graphs are re-read from their stored sources).
- `incremental.py`: fast path when an edit leaves references and symbol identity unchanged. `inference.py`: types through annotations/constructors/returns, never guesses. `modules.py`: resolves TS/JS `import:<address>` placeholders (path aliases, workspaces). `webtests.py`: links tests to endpoints by requested URL. `coverage.py`: counts unread languages. `ingest.py`: import jobs (folder, Git URL, ZIP). `versions.py`: saved versions of a project with edits.
- `store.py` decides **local vs hosted storage** through the `workspace` ContextVar. When it is set (only `api/index.py` sets it, per visitor cookie), `load()`/`repos()` read gzipped graphs from Vercel Blob and `root_for()` refuses (no local checkout). Otherwise they read SQLite.

### Parsers (`codeatlas/adapters/`)
A parser takes `(relative_path, source_text)` and returns a dict of nodes, refs, aliases, types, bases, tables, … for the resolver. `registry.py` maps extensions to parsers and loads third-party ones from the `codeatlas.adapters` entry-point group. `script.py` is TS/JS, `solidity.py` Solidity (both tree-sitter via `syntax.py`); `java.py`, `cobol.py` (also JCL, copybooks, CICS CSD), `fortran.py` are hand-written; `sql.py` extracts table access from embedded SQL.

### Analysis (`codeatlas/analysis/`)
`intel.py` (diff → changed symbols → callers, paths), `risk.py` (the risk score: how likely times how far, never points. The two learned numbers are in `accuracy/planted.json`, written by `scripts/mistake_accuracy.py`; `docs/RISK.md` states the same figures and `test_report.py` compares them), `rules.py` (business rules from refusals/conditions/arithmetic), `report.py` (change report and verdict), `selection.py` (which tests first), `guardian.py` (report between two Git revisions plus structural/layer checks), `basis.py` (how sure the links are, kept apart from the risk score), `contract.py` and `guards.py` (changes to the API, to stored data, to checks and permissions), `drift.py` (agreed structure), `history.py`, `modernize.py`, `remote.py` (GitHub versions/history for the hosted copy without Git). AI Impact: `drafts.py` indexes edited files twice (before/after) and spreads effect outward with per-edge-kind weights (`PASSES_ON`); `syntax.py` checks the drafts of each request with the parsers first: a file with a syntax error is in no finding of the rules; `detect.py` asks a model about it all the same (`HALF_TYPED`) and never tells it what the parser found (`measured`, `stopped`, `last_readable` and the wording in `frontend/src/lib/syntax.ts` keep "cannot load" and "not known" apart from 0); `meaning.py` classifies what an edit means; `certain.py` reads what runs whenever a file is loaded or a function is called, which decides what "cannot load" and "fails for certain" (`unloaded_files`, `surely_failing`): never claim either for code behind a condition; `wording.py` checks model-written sentences and sends every request of AI Impact to a model (`complete()`). `detect.py` is **Detect impact with AI**: the model gets excerpts of code and no result of the rules, and its quotes and call paths are checked. Users of a definition that was taken out go in first (`dependents`), `unsent` names the rest, `gone` says which definitions the draft has no more (what the edit did, not what follows from it), and `unclear` is asked once more and never shown as "no change"; `scripts/selection_accuracy.py` measures this without a model. Never put a rule's finding in that request, nor a rule's answer in place of the model's. `versus.py` sets both answers side by side afterwards, and judges them for edits that were run (`accuracy/edits.json`, looked up by the exact text). `trust.py` says which of the two to go by for this edit (`prefer`), from the kind of the edit and the saved scores; `test_trust.py` fails when the scores no longer support that advice. `test_agreement.py` keeps the full change report and the panels above it from contradicting each other. In `views/impact/Workbench.tsx` the editor and the summary fill the first screen, and `.bench-results` below holds the columns AI answer, Static analysis and Compared, then the conclusion. The summary at the top of the screen is `views/impact/Summary.tsx`; `frontend/src/lib/summary.ts` decides what it says, and never says "no change" while something is broken. `mending.py` is **Fix with AI**, a separate request that does get the findings of the checks: each repair is tried on a copy, and only one that parses and that every known use fits is offered. `newtest.py` is **Write this test with AI**: the server decides the path, the runner and the commands, and shows only a test that parses, imports what is there and loads the edited file; never pass on a command or package name from the model. `repairs.py` has the repair without a model and the checks for unset names and lost results. Model-written code is never run. `codeatlas/workbench.py` exposes these routes and the bundled `samples/shop` project.

### Assistant, views, live
- `assistant/recipes.py` is the default offline rule-based answerer. With `CODEATLAS_MODEL` (needs `backend[ai]`, litellm; also `CODEATLAS_API_BASE`, `CODEATLAS_TOOL_LIMIT`, `CODEATLAS_TOOL_CALLING`, `CODEATLAS_MODEL_TIMEOUT`), `agent.py` lets the model call read-only graph tools and `copilot.py` rejects citations that do not exist, falling back to the rule-based answer. `github_copilot.py` is GitHub Copilot through its SDK: locally it answers after signing in with the account of the `gh` command (`local_account.py`, `make copilot` installs it) or with `CODEATLAS_MODEL=copilot`, and on the hosted copy with the visitor's own token in the `visitor` ContextVar. Ask `github_copilot.model()` which model answers, not the environment.
- `views/`: the gist of a project (`gist.py`, with the README opening from `indexing/readme.py`), architecture layers, atlas level-of-detail bundles, business process, statement flow (`statements.py` for Python, `braced.py` for TS/JS/Solidity), exports.
- `live/`: file watching (`watch.py`), shared War-Room sessions (`room.py`), runtime traces (`traffic.py`).

### API and security gating
`codeatlas/api.py` defines the read endpoints and includes routers from `ingest.py`, `live/` and `workbench.py`. Anything that touches the filesystem (importing, `GET`/`PUT /source`, workbench, job and watch WebSockets) uses `WorkspaceRoute` / `require_workspace_socket` from `workspace_access.py`: it needs `CODEATLAS_ENABLE_WORKSPACE=1` **and** a local Host/Origin (localhost, 127.0.0.1, ::1, the test client's `testserver`, plus `CODEATLAS_ALLOWED_HOSTS`). New filesystem endpoints must use the same guard.

### Hosted deployment (Vercel)
`vercel.json` builds the frontend with `VITE_HOSTED=1` (hides local-only features) and routes `/api/*` to `api/index.py`. That file wraps the backend app with a cookie session that sets `workspace`, gzip, Vercel Blob storage, ZIP upload in 4.2 MB pieces (60 MB max), and its own versions of import/workbench routes. `codeatlas/hosted/` has accounts (`signin.py`), roles (`projects.py`, `records.py`) and the encrypted Copilot token in the visitor's cookie (`own_copilot.py`); the screens are `components/Account.tsx` and `lib/account.ts`. `docs/HOSTING.md` lists the setup. Limits there come from Vercel's free plan (4.5 MB request size, Blob listing quotas); comments in `api/index.py` and `store.py` explain them.

### Frontend (`frontend/src/`)
React 18 + TypeScript + Vite. `main.tsx` is the app shell (view switching, header, dialogs). `components/Home.tsx` is the front page, shown at `#home` and whenever no project is open; the workspace stays mounted but `inert` beneath it so unsaved edits survive; each view is a folder in `views/`; `city/` is the three.js code city behind every screen; `components/` holds shared panels (Source editor in Monaco, Copilot, NodePeek, ImportDialog); `lib/` has the API client, links/history and draft/editor helpers. Diagrams use React Flow + ELK, the atlas deck.gl, the 3D map canvas.

## Tests and fixtures

- API tests use `fastapi.testclient.TestClient(app)` and isolate storage with `monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path))` plus `CODEATLAS_ENABLE_WORKSPACE=1` when they need filesystem routes. There is no conftest; each test sets this itself.
- `test_hosted.py` stubs `vercel.blob.sync` with an in-memory dict and loads `api/index.py` as a module.
- `backend/tests/fixtures/*_golden` (py, ts, sol, java, cobol, fortran) are small hand-written projects with `expected_edges.json`. They catch regressions; they are not accuracy measures. The real figures are in `docs/TESTING.md`.
- `frontend/tests/ai-impact.test.mjs` checks that each guided-demo edit in `frontend/src/views/impact/demo.ts` matches `backend/codeatlas/samples/shop/` exactly once. Change both together.

## Docs and commit style

- `docs/` is user-facing and written in short, plain sentences. It gives measured figures with dates and states the limits honestly. When behaviour changes, update the guide it affects (`USER_GUIDE.md`, `API.md`, `ARCHITECTURE.md`, `TESTING.md`, `AI_IMPACT.md`). `docs/CodeAtlas-Documentation.pdf` is built from them with `uv run --no-project --with markdown python scripts/docs_pdf.py` (needs Chrome).
- Code comments and docstrings follow the same plain style and explain *why*.
- Commit messages: a plain-language subject saying what users get, then a bulleted body of user-visible changes.

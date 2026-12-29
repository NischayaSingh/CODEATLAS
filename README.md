# CodeAtlas

CodeAtlas turns source code into diagrams you can explore: application architecture, dependencies, business processes and statement-level flow. Nothing is drawn by hand. It reads Python, Java, TypeScript, JavaScript, Solidity, COBOL with JCL, and FORTRAN.

## Who it is for

Teams who have to change a system they did not write, such as a bank whose COBOL has run for decades. Before they change a piece of code, CodeAtlas shows what depends on it, how risky a change is and why, and what to test.

| Situation | What CodeAtlas shows |
| --- | --- |
| Change a rule in an old system | The job that runs the code, the data it writes, the business rules in it and the tests that are missing |
| Check an edit before it goes live | What the edit breaks, and with **AI Impact** what behaves differently although nothing breaks |
| Take over code you did not write | What the project is about, where to start reading and what is risky |
| Move off a mainframe in steps | Which part can move first, and what it shares with the rest |

Each one is a card on the home page and opens on an example. [Who CodeAtlas is for](docs/USE_CASES.md) has more.

## What it does

| Capability | Where to find it |
| --- | --- |
| Architecture, dependency, call and workflow diagrams from source | Explore → Architecture and Dependencies; Trace → Flow |
| The whole project as a 3D city you can walk through, which acts out change reports and routes | Explore → City, and behind every screen. The **3D** button turns it off |
| 3D map with every node named and every link drawn | Explore → 3D Map: components, files or symbols on one floor per layer |
| Drill down from application to component, symbol and statement | Double-click a component, then a symbol. Breadcrumbs lead back |
| Upstream and downstream mapping across code, tables, files and external libraries | Hover or select any box. Dependencies view has Upstream, Both and Downstream |
| Business process, statement flow and call sequence | Trace → Flow |
| Questions in plain language, with citations to source | Ask the code. Fixed rules answer, or a language model if you set one up |
| A tour of the places worth knowing first | **Guided tour** in the header |
| Diagram to source and source to diagram | Click a box to open its lines. Pick a file or place the cursor to highlight it |
| Grouping and abstraction levels | Folders or Components, tests hidden by default, crowded layers collapse to "+N more" |
| Change report: verdict with a reason for every point, paths to the API and database, business rules, missing tests, which tests to run first, where the analysis stops | Impact: pick a function, paste a diff or compare Git versions. Or ask |
| Edit several files and see what the edits affect before saving: broken callers, affected files and APIs, tests to run, a patch or a new version | **AI Impact** in the menu, or **Edit & Analyze** above any source file. Press **Try AI Impact** on the home page for a guided example |
| Let AI say what an edit does, with every quote checked against the source | AI Impact → **Detect impact with AI**, if a language model is set up |
| Let AI correct an edit that went wrong. Its code is tried on a copy before you see it | AI Impact → **Fix with AI** |
| Compare the AI with the static analysis, and see how often each is right | AI Impact → **Compared**, and **Trust** |
| Instant overview | Explore → Insights: what the system is, where to start, what is risky |
| Export | SVG, PNG and self-contained interactive HTML of the diagram on screen |

## Project layout

| Folder | What is in it |
| --- | --- |
| `backend/` | The Python service: indexing, analysis, views, questions and tests |
| `frontend/` | The React web app, one folder per view |
| `demo/` | Small sample projects to explore |
| `docs/` | Guides, reference, project records and media |
| `scripts/` | Running, seeding and benchmarking |

## Documentation

| Document | For |
| --- | --- |
| [Who CodeAtlas is for](docs/USE_CASES.md) | The problem, four situations with an example each, and what it does not do |
| [Requirements coverage](docs/REQUIREMENTS.md) | How each requirement in the problem statement is met, and the limits |
| [User guide](docs/USER_GUIDE.md) | Every screen and how to use it |
| [AI Impact](docs/AI_IMPACT.md) | Edit code and see what it affects: a demo, how the numbers are made, the limits |
| [Architecture](docs/ARCHITECTURE.md) | How source code becomes diagrams and answers |
| [Setup and operation](docs/SETUP.md) | Install, run, configure, security, troubleshooting |
| [API, command line and MCP](docs/API.md) | Endpoints and tools |
| [Testing and accuracy](docs/TESTING.md) | Checks, scores, performance and known gaps |
| [What the risk score is based on](docs/RISK.md) | How likely times how far, learned from mistakes that we planted in CodeAtlas and tested on another project |
| [A real change, step by step](docs/WALKTHROUGH.md) | Removing a payment check: what breaks, and which tests catch it |
| [The guides as one PDF](docs/CodeAtlas-Documentation.pdf) | For submission or printing |

## Run locally

Install uv, Node 20.19+ and Git. From the project directory run:

    make setup
    make demo
    make dev

Open http://localhost:5173. Run the CI checks with `make check`. Docker Compose definitions are also included.

## Index and evaluate

    PYTHONPATH=backend .venv/bin/codeatlas index /path/to/repo
    PYTHONPATH=backend .venv/bin/codeatlas eval backend/tests/fixtures/py_golden

The index is stored in .codeatlas/atlas.sqlite. CODEATLAS_DATA overrides the directory. The golden evaluator compares all emitted resolved, non-containment relationships against a hand-authored set and checks expected dynamic calls separately. That is a check against breaking things, not a measure of accuracy. For accuracy on published benchmarks and real projects, and for the experiment on real pull requests, see [docs/TESTING.md](docs/TESTING.md).

For the timed hackathon walkthrough see [DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md).

## Five-minute demonstration

Run `make demo` and `make dev`.

1. **Architecture.** Choose `banking-java`. Point at the layers: entry points, interface, business logic, data access, stores, external systems. Hover `TransferService.java` to trace what depends on it and what it uses.
2. **Drill down.** Double-click `TransferService.java`, then `transfer`. The business process shows the validation, rejection, fraud check, and the account and audit writes.
3. **Both directions.** Switch to Statements and click a line in the source. The matching box is outlined.
4. **In three dimensions.** Open Explore → 3D Map. Press Spin, then click `TransferService.java`: its upstream links turn amber and downstream blue. Double-click it to see only its neighbourhood.
5. **Ask.** "Explain the complete money transfer workflow", then "Which modules are affected if calculateFee changes?" Each cited name opens its source.
6. **Legacy.** Choose `app` (AWS CardDemo) and ask "What are the dependencies of COACTUPC?" Then choose `fortran-payroll` and ask for an overview.
7. **Export and trust.** On Architecture, export the diagram as HTML and open the file. Then open Trust to show how often the links are right on real projects, and how often the suggested tests catch real faults.

## Supported languages

| Language | What is read | Limits |
| --- | --- | --- |
| Python | Syntax tree: calls, imports, inheritance, routes, SQL. Calls through objects follow annotations, constructors and return types. Calls picked from a table, by `getattr` or by a task queue are linked as inferred | A name put together from input at run time stays unresolved |
| TypeScript, JavaScript | Syntax tree: imports with path aliases and workspaces, classes, hooks, stores, React components, Express, NestJS and Next.js routes, requests to your own API, Prisma, Mongoose, TypeORM and SQL, tests | Types are not checked as the compiler does. Vue and Svelte files are not read |
| Solidity | Syntax tree: contracts, inheritance, modifiers, `require` and custom errors, stored variables, Foundry and Hardhat tests, calls from a website | Assembly blocks are not followed |
| Java | Classes, methods, types, Spring mappings, JPA entities, repositories, JDBC strings | A brace-aware parser, not a full compiler. Calls that depend on generics or lambdas can be missed |
| COBOL, JCL | Programs, paragraphs, PERFORM, CALL, CICS, SQL, copybooks, datasets | Common constructs, not the complete grammar |
| FORTRAN | Fixed and free form: modules, program units, USE, CALL, file I/O, COMMON, embedded SQL | Common constructs, not the complete grammar |

## How to add a language in 1 file

Implement a module exposing a function that returns an extension-to-parser mapping. A parser receives `(relative_path, source_text)` and returns symbols, source-line references, and resolver metadata. See `backend/codeatlas/adapters/cobol.py` and the registry. Declare your mapping factory as a `codeatlas.adapters` Python package entry point, install it alongside CodeAtlas, then restart and index a fixture.

## Demo repositories

The **transactions** sample is a small working FastAPI and SQLite application. Use it to follow POST /transactions through validation and persistence. The **tutorial** repository is the upstream Flask tutorial. The **app** repository contains AWS CardDemo. The **django** repository is the upstream Django package used for scale measurements. **banking-java** is a small Spring money-transfer service and **fortran-payroll** a small payroll run, both written for this project. Each is indexed from source by `make demo`.

The browser can also index a local directory, an HTTPS Git repository, or a ZIP upload. Select a symbol to see its lines in Monaco. Use Cmd/Ctrl-K for symbol search. Edit source explicitly in the local editor and save to update the index. Repository paths entered in a container must be visible in its filesystem.

For optional model-assisted wording, install `backend[ai]`, configure `CODEATLAS_MODEL` and the corresponding provider environment variables. The default answerer runs locally. Configuring a remote model sends the question and retrieved facts to that provider.

## Try it offline

Open [the portable transaction viewer](docs/media/CodeAtlas.html) directly; it needs no server. The following SVG is a real relationship export from the sample.

![Transaction graph generated by CodeAtlas](docs/media/atlas.svg)

## Verification and operations

- `make check` regenerates the client, checks formatting, runs the test suite and builds the production UI.
- `make acceptance` follows the cross-language API demo three times and reports local p95 response times. Run after `make demo`.
- `make benchmark` indexes 1,000 files in a temporary workspace and measures an incremental comment edit. Open `/benchmark.html` on the dev server for the browser panning test.
- `PYTHONPATH=backend .venv/bin/codeatlas diff /path/to/repo --base HEAD~1 --head HEAD` prints the change report for a Git revision range as JSON. Add `--markdown` for text.
- `docker compose up --build` builds the API and web application. In that deployment the mounted demo sources are under `/repos/demo`. Indexing from the browser is off there, because workspace access is disabled by default.
- **Watch files** opts the selected repository into filesystem monitoring while its browser connection is open. **Edit source** saves directly to the local file and checks for concurrent changes.
- Run the application on a trusted local machine. The backend can read and edit indexed source paths accessible to its process.

See [verification results](docs/PROGRESS.md) and [engineering decisions](docs/DECISIONS.md).

## Live local AI

On the prepared Mac, run `make verify-ai` to start the local model, issue an uncached FastAPI request, check the model's extra get_node call and verify the source citation. Run `make dev-ai` to start both the model and application. Use `CODEATLAS_PORT=8141 VITE_PORT=5191 make dev-ai` if the default ports are busy. The model server binds to loopback on port 11447. The launcher stops it on exit.

The source ZIP excludes model weights, platform binaries, caches and downloaded repositories. For a fresh checkout, run the setup steps above, install the optional dependency with `uv pip install --python .venv/bin/python -e 'backend[ai]'`, then set LLAMA_SERVER to the absolute path of a llama.cpp server and GGUF_MODEL to a compatible GGUF file. The verified combination used Qwen3 0.6B Instruct and llama-server on CPU. Other models can differ in tool use and citation accuracy.

For an existing provider, set CODEATLAS_MODEL and the provider's credentials in the environment. CODEATLAS_API_BASE selects a compatible endpoint. CODEATLAS_TOOL_LIMIT caps model calls to graph tools at 1–8. Set CODEATLAS_TOOL_CALLING=0 for a provider without function calling. Check the mode and grounding separately. An invalid or unavailable response falls back to local graph evidence and can be retried.

## Collaboration, review and traces

- **Map** — drag to pan and use pinch or Ctrl-wheel for continuous zoom. Plain scrolling changes the semantic level. Recenter resets scale and position. The benchmark exercises continuous 2D movement after warmup. Semantic level changes trigger separate graph requests.
- **War-Room** — open the same repository on the same server in two tabs. Choose Present in one and Follow in the other. Join shares a cursor without moving the camera. The room relays normalized cursor coordinates, 2D pan, scale, level and selection. Use one presenter per room. Presence is ephemeral and requires one backend process. Use a trusted network.
- **Traffic** — run `make trace-demo`, then select transactions, Code and Runtime traffic. The demo calls validate three times. In another trusted Python checkout use `CODEATLAS_DATA=/absolute/path/to/CodeAtlas/.codeatlas /absolute/path/to/CodeAtlas/.venv/bin/codeatlas trace -- python app.py` or replace the final command with `pytest`. This executes the program. Current-thread Python calls are matched to indexed symbols. Unobserved means absent from this run. A new trace replaces the previous run. For production, collect OpenTelemetry spans with repository revision and code locations, then map parent and child spans to symbol IDs before comparing with static calls. No telemetry collector is bundled.
- **Guardian** — run `.venv/bin/codeatlas diff --base main --head HEAD --markdown` in a Git checkout. It gives the same change report as the Impact view, plus new links between domains, new circular dependencies and broken layer rules. Define forbidden layer relationships under `forbid` in .codeatlas.yml. The workflow writes a job summary and posts a comment on same-repository pull requests when GitHub grants write access. Forks receive a summary only.
- **MCP** — start `.venv/bin/codeatlas-mcp REPO_ID` from the project root as a stdio server. GET /repos on the API lists IDs. Set CODEATLAS_DATA to the absolute index directory when launching from another directory. The 11 read-only tools include source retrieval. Connect only trusted clients.

[Play the 72-second offline walkthrough](docs/media/walkthrough.mp4). It animates the indexed route, change impact, model evidence, CardDemo and performance results.

## Licence

The original CodeAtlas code is released under the [MIT License](LICENSE). Third-party materials retain their own licences and notices.

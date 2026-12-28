# System architecture

CodeAtlas has two parts: a Python service that turns source code into a graph, and a web app that draws it.

```text
  Folder · Git URL · ZIP
            |
            v
  +--------------------+     one parser per language
  | Parsers (adapters) |     Python · Java · TypeScript/JavaScript
  |                    |     Solidity · COBOL/JCL · FORTRAN
  +--------------------+
            |  symbols and references, cached per file
            v
  +--------------------+
  | Resolver           |     names, imports, inheritance, types
  +--------------------+
            |  graph: nodes and edges, each with a source line
            v
  +--------------------+
  | SQLite index       |
  +--------------------+
            |
            v
  +--------------------+     architecture · flow · impact · paths
  | FastAPI service    |     history · questions · export
  +--------------------+
            |  JSON and WebSocket
            v
  +--------------------+
  | React web app      |     diagrams, 3D map, source editor
  +--------------------+
```

## Where the code is

Paths are inside `backend/codeatlas/`.

| Folder | Holds |
| --- | --- |
| `adapters/` | One parser per language |
| `indexing/` | Reading a repository, resolving it and storing the graph |
| `views/` | Turning the graph into diagrams and exports |
| `analysis/` | Impact, history, review and modernization |
| `assistant/` | Answering questions |
| `live/` | File watching, shared sessions and run-time traces |

`api.py`, `cli.py`, `mcp_server.py` and `models.py` sit at the top: the three ways in, and the shared data model.

In the web app, `frontend/src/views/` has one folder per view, `components/` the shared pieces, `lib/` helpers and `styles/` the global styles.

## The graph

Everything the app shows comes from one model (`backend/codeatlas/models.py`).

- A **node** is a symbol: module, class, function, method, endpoint, program, paragraph, table, data file, external library and so on. It carries its file and line range, layer, and metrics (size, complexity, links in and out, churn, ownership).
- An **edge** is a relationship such as calls, imports, inherits, reads, writes or routes to. It carries the source lines that prove it, a confidence, and how it was resolved: exact, import, heuristic, unresolved, runtime or git.

A function that is handed over, such as a click handler or a callback, is linked as *refers to*, not *calls*. Somebody else decides whether it runs. Impact follows both.

Keeping evidence on every edge is what lets a diagram, an answer and the source editor point to the same line.

## Indexing

1. **Select files.** In a Git repository, the files Git knows about; otherwise every file not ignored. Vendored folders, libraries bundled with a Solidity project and files over 1 MB are skipped. `indexing/coverage.py` counts the files in languages that are not read, so the app can say what is missing. Source is read, never executed.
2. **Parse.** Each file is parsed on its own and the result cached by content, so unchanged files are not parsed again. Large repositories are parsed in parallel.
3. **Resolve.** Names are matched across files through imports, re-exports, inheritance and wildcard imports.
4. **Infer types.** When a call goes through an object, `indexing/inference.py` follows annotations, constructors, return types, attributes, loop variables and `with` blocks. It only adds a link to a symbol that exists in the index, and where nothing declares a type it does not guess. Django, Flask-SQLAlchemy and SQLModel classes count as the tables they are stored in.
5. **Group and measure.** Files are grouped into folders and domains, and metrics and unused code are computed.
6. **Tie tests to APIs.** `indexing/webtests.py` links a test to an endpoint when it requests a matching address, such as `client.get("/orders/7/")`. These links are marked as inferred.
7. **Follow COBOL transfers.** A program often names the next one in a variable. `adapters/transfers.py` reads which names are put into it, line by line and from tables of names, and the link keeps both lines as evidence. A variable that is filled from outside stays a variable.
8. **Store.** The graph is written to SQLite. A small edit that leaves the references unchanged takes a faster path. A project indexed by an older version of CodeAtlas is read again the first time it is opened.

## Turning the graph into views

| View | Module | Method |
| --- | --- | --- |
| Layered architecture | `views/architecture.py` | Assigns each file to a layer (`tiers`), which the city and the maps use too; collapses crowded ones |
| Guided tour | `views/tour.py` | Picks up to five places from the entry points, the calls behind them, the use of each function and the data |
| Treemap atlas | `views/atlas.py` | Aggregates the hierarchy into levels |
| Business process | `views/business.py` | Reads conditions, refusals and data access as steps |
| Statement flow | `views/statements.py`, `views/flow.py` | Control-flow graph from each function's body |
| Change impact | `analysis/intel.py` | Reads a diff into changed code, finds what still uses anything it moves or deletes, walks callers backwards and scores the change |
| Business rules | `analysis/rules.py` | Finds refusals, decisions and calculations in each function's statements |
| Change report | `analysis/report.py` | Joins impact, rules and tests into paths, a checklist and a verdict, and lists the calls that could not be followed |
| Which tests first | `analysis/selection.py` | Orders tests by how few calls they are from the change and by the words they share with it |
| Evidence | `analysis/basis.py` | Grades how sure the links behind a report are, apart from the risk |
| Promises | `analysis/contract.py`, `analysis/guards.py` | What a change does to the API, to stored data, and to checks, permissions and error handling |
| Drift | `analysis/drift.py` | Compares the structure with the agreed one in `.codeatlas-baseline.json` |
| Gist | `views/gist.py`, `indexing/readme.py` | What a project is about: the opening of its README, and the ideas, abilities and tools read from the code |
| Accuracy | `accuracy/` | Saved scores that the Trust view shows. `scripts/accuracy.py` and `scripts/regressions.py` write them |
| Guardian | `analysis/guardian.py` | The same report for two Git revisions, with structural changes |
| AI Impact | `analysis/drafts.py`, `analysis/meaning.py` | Indexes the edited text in memory, joins it with the original graph and follows the effect outward. `meaning.py` tells what an edit means; `wording.py` checks a model's sentences; `indexing/versions.py` saves versions |
| Directions | `analysis/intel.py` | Shortest and alternative paths |
| History | `analysis/history.py`, `indexing/past.py` | Parses sampled commits. The samples come without Git, so their versions are kept in `samples/history` |
| Modernization | `analysis/modernize.py` | Ranks candidate boundaries and migration waves |
| Export | `views/exports.py` | HTML, SVG, Mermaid, JSON and Markdown |

The risk score of a change is the sum of its reasons, up to 100. From 65 it is high, from 35 medium.

| Reason | Points |
| --- | --- |
| Entry points that depend on it: one, two to four, more | 15, 20, 25 |
| Other functions that rely on it: up to 4, up to 19, more | 5, 10, 15 |
| It leads to a write, or is stored data itself | 20 |
| Only code that uses it writes | 12 |
| It leads to a read, or only code that uses it reads | 8, 5 |
| It enforces business rules, or only works out results | 15, 8 |
| Complexity from 10, from 20 | 5, 10 |
| Longest function changed: from 15 lines, from 30 | 15, 25 |
| Changed in the last year (needs Git history): once, more often | 10, 20 |
| Breaks a layer rule, or adds a circular dependency (Git revisions) | 20, 10 |
| Breaks what the API promises, or removes or renames stored data (Git revisions) | 20, 20 |
| Changes a check, a permission or the handling of errors (Git revisions) | 10 |
| Takes away a file or function that other files still import | 65 |

The same score appears in the inspector, the answers to questions, Guardian and the change report. Compare and Modernize score many pieces of code at once and leave recent changes out. That no test reaches the code is reported without points. [RISK.md](RISK.md) compares the score with later bug fixes.

A test that runs the code counts as weak when neither it nor its helpers seem to check a result, or when the code can refuse something and no test looks for that. This is judged from the words in the test.

## Questions

`assistant/recipes.py` classifies a question, looks up the facts in the graph and writes an answer that cites them. `assistant/topics.py` answers ordinary ones, such as "how is the fee calculated?": it takes the subject and the act out of the question, finds the code whose name, description or statements have both, and shows those statements. When only names match, the answer is marked as a search. If a model is configured, `assistant/agent.py` lets it call a fixed set of read-only graph tools, and `assistant/copilot.py` rejects citations that do not exist, falling back to the rule-based answer.

## Web app

React and TypeScript, built with Vite. The API types are generated from the backend's OpenAPI description, so the two cannot drift silently.

| Library | Used for |
| --- | --- |
| deck.gl | The zoomable atlas |
| React Flow and ELK | Flow and dependency diagrams |
| Canvas | The 3D map |
| three.js | The code city behind the screens (`frontend/src/city/`): `model.ts` plans it, `paint.ts` colours it, `scene.ts` draws it, `CityStage.tsx` ties it to the app |
| Monaco | The source editor |

## Adding a language

A parser receives `(relative_path, source_text)` and returns symbols, references with line numbers, and hints for the resolver. `adapters/registry.py` maps file extensions to parsers.

To add one without changing CodeAtlas, publish a Python package with an entry point in the `codeatlas.adapters` group that returns an extension-to-parser mapping, install it next to CodeAtlas and restart.

## Design decisions

- **Static analysis, not execution.** Any codebase can be read safely. The cost is that run-time dispatch stays unresolved, and it is marked as such.
- **One graph for everything.** Views, answers and exports cannot disagree with each other.
- **SQLite.** No database server to install.
- **Offline first.** Nothing about your code is sent anywhere unless you configure a hosted model.

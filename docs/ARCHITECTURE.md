# System architecture

CodeAtlas has two parts: a Python service that turns source code into a graph, and a web app that draws it.

```text
  Folder · Git URL · ZIP
            |
            v
  +--------------------+     one parser per language
  | Parsers (adapters) |     Python · Java · COBOL/JCL · FORTRAN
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

Keeping evidence on every edge is what lets a diagram, an answer and the source editor point to the same line.

## Indexing

1. **Select files.** In a Git repository, the files Git knows about; otherwise every file not ignored. Vendored folders and files over 1 MB are skipped. Source is read, never executed.
2. **Parse.** Each file is parsed on its own and the result cached by content, so unchanged files are not parsed again. Large repositories are parsed in parallel.
3. **Resolve.** Names are matched across files through imports, re-exports, inheritance and wildcard imports.
4. **Infer types.** When a call goes through an object, `indexing/inference.py` follows annotations, constructors, return types, attributes, loop variables and `with` blocks. It only adds a link to a symbol that exists in the index, and where nothing declares a type it does not guess.
5. **Group and measure.** Files are grouped into folders and domains, and metrics and unused code are computed.
6. **Store.** The graph is written to SQLite. A small edit that leaves the references unchanged takes a faster path.

## Turning the graph into views

| View | Module | Method |
| --- | --- | --- |
| Layered architecture | `views/architecture.py` | Assigns each component to a layer; collapses crowded ones |
| Treemap atlas | `views/atlas.py` | Aggregates the hierarchy into levels |
| Business process | `views/business.py` | Reads conditions, refusals and data access as steps |
| Statement flow | `views/statements.py`, `views/flow.py` | Control-flow graph from each function's body |
| Change impact | `analysis/intel.py` | Walks callers backwards and scores them |
| Directions | `analysis/intel.py` | Shortest and alternative paths |
| History | `analysis/history.py` | Parses sampled commits |
| Modernization | `analysis/modernize.py` | Ranks candidate boundaries and migration waves |
| Export | `views/exports.py` | HTML, SVG, Mermaid, JSON and Markdown |

The risk score of a change is the highest severity among affected symbols, scaled to 100. Severity weighs how close the symbol is, how certain the link is, how many others use it and whether it is an entry point.

## Questions

`assistant/recipes.py` classifies a question, looks up the facts in the graph and writes an answer that cites them. If a model is configured, `assistant/agent.py` lets it call a fixed set of read-only graph tools, and `assistant/copilot.py` rejects citations that do not exist, falling back to the rule-based answer.

## Web app

React and TypeScript, built with Vite. The API types are generated from the backend's OpenAPI description, so the two cannot drift silently.

| Library | Used for |
| --- | --- |
| deck.gl | The zoomable atlas |
| React Flow and ELK | Flow and dependency diagrams |
| Canvas | The 3D map |
| Monaco | The source editor |

## Adding a language

A parser receives `(relative_path, source_text)` and returns symbols, references with line numbers, and hints for the resolver. `adapters/registry.py` maps file extensions to parsers.

To add one without changing CodeAtlas, publish a Python package with an entry point in the `codeatlas.adapters` group that returns an extension-to-parser mapping, install it next to CodeAtlas and restart.

## Design decisions

- **Static analysis, not execution.** Any codebase can be read safely. The cost is that run-time dispatch stays unresolved, and it is marked as such.
- **One graph for everything.** Views, answers and exports cannot disagree with each other.
- **SQLite.** No database server to install.
- **Offline first.** Nothing about your code is sent anywhere unless you configure a hosted model.

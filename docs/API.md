# API, command line and MCP reference

The service runs on http://localhost:8000. Interactive documentation is at http://localhost:8000/docs while it is running, and the web app reaches it under `/api`. There is no sign-in: see the security note in [SETUP.md](SETUP.md).

This file lists the endpoints in `frontend/openapi.json`, which is generated from the code.

## Repositories and loading

| Request | Parameters | Returns |
| --- | --- | --- |
| `GET /repos` | none | list of Repo |
| `POST /repos` | body: Request | Job |
| `POST /repos/upload` | file upload | Job |
| `POST /repos/{repo}/refresh` | `repo` | Job |
| `DELETE /repos/{repo}` | `repo` | nothing (204) |
| `GET /jobs/{key}` | `key` | Job |
| `GET /health` | none | Health |

`DELETE /repos/{repo}` takes a project out of CodeAtlas. A folder it was pointed at is left alone; a copy that CodeAtlas downloaded or unpacked is deleted.

`Stats.gap` and a finished job's `note` say which source files were found but not read, such as TypeScript. Both are empty when that is a small share of the project.

## Views of the graph

| Request | Parameters | Returns |
| --- | --- | --- |
| `GET /repos/{repo}/atlas` | `repo`, `level` (optional) | Atlas |
| `GET /repos/{repo}/architecture` | `repo`, `level` (optional), `focus` (optional), `tests` (optional), `full` (optional) | Architecture |
| `GET /repos/{repo}/graph` | `repo` | Atlas |
| `GET /repos/{repo}/dependency-cycles` | `repo` | list of list of string |
| `GET /flow/exec/{key}` | `key`, `repo`, `depth` (optional), `hide_noise` (optional) | list of Message |
| `GET /flow/{mode}/{key}` | `mode`, `key`, `repo`, `depth` (optional), `direction` (optional), `hide_noise` (optional) | Diagram |
| `GET /paths` | `repo`, `from`, `to`, `k` (optional) | list of Route |
| `GET /lenses/{name}` | `name`, `repo` | object |
| `GET /repos/{repo}/gist` | `repo` | Gist: what the project is about, its main ideas, what it does, one way through it and its tools |
| `GET /tours` | `repo` | list of TourStop: `id` of the code, `title` and `note` |
| `GET /repos/{repo}/stats` | `repo` | Stats |
| `GET /eval/trust` | none | object |
| `GET /repos/{repo}/traffic` | `repo` | Traffic |

The Atlas of `/repos/{repo}/graph` has `tiers`: the layer of each file, as in the architecture diagram.

## Symbols and source

| Request | Parameters | Returns |
| --- | --- | --- |
| `GET /search` | `repo`, `q` (optional) | list of Node |
| `GET /nodes/{key}/neighbors` | `key`, `repo`, `dir` (optional), `depth` (optional), `kinds` (optional) | Atlas |
| `GET /nodes/{node_id}` | `node_id`, `repo` | Node |
| `GET /source` | `repo`, `path`, `start` (optional), `end` (optional) | Source |
| `PUT /source` | body: Edit | Repo |
| `GET /locate` | `repo`, `path`, `line` | Node |

## Impact, questions and planning

| Request | Parameters | Returns |
| --- | --- | --- |
| `POST /impact` | body: Change | Impact |
| `POST /report` | body: Change | Report |
| `POST /ai/ask` | `stream` (optional), body: Question | Answer |
| `GET /ai/explain/{key}` | `key`, `repo` | Answer |
| `GET /ai/cached-explanation/{key}` | `key`, `repo` | Answer |
| `GET /contracts/copybook/{key}` | `key`, `repo` | Contract |
| `POST /modernize/plan` | body: Candidate | Plan |

`Answer.grounding` is `grounded`, `partial`, `ungrounded`, or `names` when a search found names but nothing explains them. `Answer.mode` is `offline` for fixed rules or `model`.

## Edits that are not saved

[AI_IMPACT.md](AI_IMPACT.md) explains the answers.

| Endpoint | Input | Returns |
| --- | --- | --- |
| `POST /drafts/analyze` | body: Drafts | What the edits could affect. 409 if a newer request from the same page took its place, or the original changed |
| `GET /drafts/baseline` | `repo`, `path` | Whether the calls into a file fit, before any edit |
| `POST /drafts/patch` | body: Drafts | One patch for all edits |
| `POST /drafts/save` | body: Drafts | The new version. The original is untouched |
| `POST /drafts/explain` | body: Drafts, `consent`, `to` | The summary, by a model only if one is set and `consent` is true |
| `POST /drafts/detect` | body: Drafts, `consent`, `to` | What a language model finds in the edits, given code and no result of the rules. `status` is `findings`, `none`, `rejected` or `unavailable`. Refused with 403 without `consent`. `to` is the model that the reader agreed to, as `/drafts/assistant` names it. Both requests are refused with 409 if another one would answer |
| `GET /drafts/assistant` | | Whether a model is set |
| `GET`, `POST`, `DELETE /session` | `copilot` | The GitHub account of this computer, and whether its Copilot answers. `POST` with `copilot` gets what is missing first: ask again until `copilot_getting` is false, then see `copilot_problem` |
| `GET /repos/{repo}/versions` | | The original and its saved versions |
| `GET /repos/{repo}/patch` | | How a version differs from what it was made from |
| `POST /repos/sample` | | Adds the sample shop |

Drafts: `repo`, `files` (up to 40 of `path`, `text` and `base`, the SHA-256 of the original) and `page`. Two more are optional. `revision` counts the edits of a page, and the answer repeats it, so that a late answer can be told from a newer one. `watch` names findings of earlier answers (`kind`, `caller`, `target`), and the answer says for each whether it is open, resolved or undecided.

## History

| Request | Parameters | Returns |
| --- | --- | --- |
| `GET /git/snapshots` | `repo` | list of Commit |
| `GET /git/snapshot/{sha}` | `sha`, `repo` | Frame |
| `GET /git/compare/refs` | `repo` | file or JSON |
| `GET /git/compare` | `repo`, `base`, `head` | file or JSON |

For a sample project, `Frame.about` says what its versions are and `Frame.link` where the project itself is.

## Export

| Request | Parameters | Returns |
| --- | --- | --- |
| `POST /export` | body: Export | file or JSON |

## Request bodies

**Candidate**

| Field | Type | Required |
| --- | --- | --- |
| `repo` | string | yes |
| `domain` | string | yes |

**Change**

| Field | Type | Required |
| --- | --- | --- |
| `repo` | string | yes |
| `ids` | list of string | no |
| `diff` | string | no |
| `base` | string | no |
| `head` | string | no |

Give `ids`, a `diff`, or a `base` revision. Without `head`, the comparison runs to `HEAD`; for `/report`, `working copy` includes work that is not committed.

**Edit**

| Field | Type | Required |
| --- | --- | --- |
| `repo` | string | yes |
| `path` | string | yes |
| `original` | string | yes |
| `text` | string | yes |

**Export**

| Field | Type | Required |
| --- | --- | --- |
| `repo` | string | yes |
| `format` | string | yes |
| `level` | integer | no |
| `ids` | list of string | no |

**Question**

| Field | Type | Required |
| --- | --- | --- |
| `repo` | string | yes |
| `question` | string | yes |
| `selection` | string | no |
| `view` | ViewContext | no |

**Request**

| Field | Type | Required |
| --- | --- | --- |
| `path` | string | no |
| `url` | string | no |

## WebSockets

| Address | Purpose |
| --- | --- |
| `/ws/jobs/{job}` | Progress of an indexing job |
| `/ws/repos/{repo}` | Watch files and report changes |
| `/ws/room/{repo}` | War-Room presence: cursor, view and selection |

## Command line

Run from the project folder with `PYTHONPATH=backend`.

| Command | Does |
| --- | --- |
| `codeatlas index PATH_OR_HTTPS_URL` | Index a repository |
| `codeatlas eval FIXTURE_FOLDER` | Score the analyzer against hand-labelled edges |
| `codeatlas diff PATH --base REV --head REV [--markdown]` | The change report for a Git range |
| `codeatlas baseline PATH --approve` | Writes the structure as it is to `.codeatlas-baseline.json`. Commit the file to agree on it |
| `codeatlas baseline PATH` | What is new since then, with file and line. Ends with 1 when a layer rule is broken or a circle was added |
| `codeatlas trace -- COMMAND` | Run a Python command and record the calls it makes, also those that pass through a framework. Impact and change reports then use them. This executes your code |

## MCP server

Gives an AI assistant read-only access to one indexed repository over stdio.

```bash
.venv/bin/codeatlas-mcp REPOSITORY_ID
```

`GET /repos` lists the identifiers.

| Tool | Input |
| --- | --- |
| `search_symbols` | query |
| `get_node` | id |
| `get_neighbors` | id |
| `find_paths` | start, end |
| `impact` | id |
| `get_source` | id |
| `get_cfg` | id |
| `get_exec_path` | id |
| `list_entry_points` | none |
| `list_tables` | none |
| `lens` | name |

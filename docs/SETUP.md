# Setup and operation

## What you need

| Tool | Version |
| --- | --- |
| Python | 3.11 or newer (the Makefile creates a 3.12 environment) |
| [uv](https://docs.astral.sh/uv/) | Any recent version |
| Node.js | 20.19 or newer |
| Git | Any recent version |

## Install and run

From the project folder:

```bash
make setup
```

```bash
make demo
```

```bash
make dev
```

`make setup` installs the backend and frontend. `make demo` downloads the public demo repositories (Flask, AWS CardDemo, Django, Healthchecks) and indexes them with the bundled samples; it needs a network connection the first time. `make dev` starts the API on port 8000 and the web app on port 5173.

Open http://localhost:5173.

If those ports are busy:

```bash
CODEATLAS_PORT=8141 VITE_PORT=5191 make dev
```

## Load your own code

In the app, press **Add repository** (or **Use my own repository** on the welcome screen) and give a folder on this computer, an HTTPS Git URL, or a ZIP file. Giving the same Git URL again downloads new commits, unless you edited that copy in the app. For a private repository, clone it yourself and give the folder.

Python, Java, TypeScript, JavaScript, Solidity, COBOL, JCL and FORTRAN are analyzed. A project with none of these is refused.

From the command line:

```bash
PYTHONPATH=backend .venv/bin/codeatlas index /path/to/repository
```

Indexing reads source code and never runs it. Files over 1 MB are skipped, as are `.git`, `node_modules`, `vendor`, virtual environments and anything Git ignores. A ZIP upload is limited to 100 MB (300 MB unpacked, 20,000 files).

## Where data is kept

The index is a SQLite database at `.codeatlas/atlas.sqlite`. Delete that folder to start again. `CODEATLAS_DATA` moves it elsewhere.

## Optional language model

Without any configuration, questions are answered from the code graph on your machine.

A local model (llama.cpp server and a GGUF model file):

```bash
uv pip install --python .venv/bin/python -e 'backend[ai]'
```

```bash
LLAMA_SERVER=/path/to/llama-server GGUF_MODEL=/path/to/model.gguf make dev-ai
```

A hosted model: set `CODEATLAS_MODEL` and your provider's credentials in the environment. This sends the question and the retrieved facts about your code to that provider.

| Setting | Meaning | Default |
| --- | --- | --- |
| `CODEATLAS_DATA` | Index folder | `.codeatlas` |
| `CODEATLAS_PORT` | API port | `8000` |
| `VITE_PORT` | Web app port | `5173` |
| `CODEATLAS_MODEL` | Model name; unset means graph-only answers | unset |
| `CODEATLAS_API_BASE` | Address of a compatible model endpoint | provider default |
| `CODEATLAS_TOOL_LIMIT` | Graph lookups a model may make, 1 to 8 | `8` |
| `CODEATLAS_TOOL_CALLING` | Set `0` for a model without function calling | `1` |
| `CODEATLAS_MODEL_TIMEOUT` | Seconds to wait for the model | `30` |

## Docker

`docker-compose.yml` defines the API and web app:

```bash
docker compose up --build
```

The Docker setup has not been run on the development machine, so treat it as untested.

## Hosted on Vercel

`api/index.py` serves the hosted version, with each visitor's projects in private Vercel Blob storage.

| Limit | Value | Why |
| --- | --- | --- |
| ZIP or GitHub download | 60 MB | Memory and time of one request. Larger ZIPs than 4 MB are sent in pieces |
| Map of a project | 60 MB before compression, about 1,000 large Python files | The free plan has 2 GB of memory |
| Storage operations | 2,000 a month on the free plan | Adding a project and opening the page each use at least one. Vercel closes the storage for 30 days when they run out |

**A language model.** Set `CODEATLAS_MODEL` and the provider's key, such as `GROQ_API_KEY`, in the Vercel project. Every visitor's questions then go to that provider with the code they are about, and count towards your key. The Ask panel says so. Without `CODEATLAS_MODEL`, rules answer and nothing is sent.

**Private links.** There are no accounts. A project belongs to a random key kept in a cookie. **Home → Your projects → Copy private link** gives a link with that key, which opens the same projects in another browser. Whoever has the link has full access, and it cannot be withdrawn; to end it, remove the projects and add them again from a browser that never opened it.

**Removing stored projects.** Projects can be removed by the browser that added them. The owner of the Vercel project can see and delete everything under **Storage** in the Vercel dashboard. Each folder there is one visitor.

## Security

The API has no sign-in. By default it blocks repository indexing and uploads, indexing job status, source reads and edits, and file watching. Health and the indexed graph views remain available. For a hosted demo, use a fresh data directory seeded only with public samples. Never mount private repositories or proxy a local development server to the internet.

`make dev` enables workspace access on loopback. Set `CODEATLAS_ENABLE_WORKSPACE=1` only when starting a backend for trusted local use. Leave it unset on any hosted backend, including the origin behind a frontend proxy.

Workspace requests are also refused unless they come from a page on this computer, so another website open in the same browser cannot read or change source. `CODEATLAS_ALLOWED_HOSTS` (comma separated) adds host names to trust.

## If something goes wrong

| Symptom | What to try |
| --- | --- |
| Port already in use | Stop the other server, or set `CODEATLAS_PORT` and `VITE_PORT` |
| The web page loads but shows no repositories | Run `make demo`, or index a folder |
| A change to the analyzer is not visible | Index the repository again |
| `make setup` cannot find uv | Install uv, then open a new terminal |
| "Operation not permitted" on macOS | Allow your terminal to read the folder in System Settings → Privacy & Security → Files & Folders |

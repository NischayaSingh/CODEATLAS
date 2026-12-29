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

Indexing reads source code and never runs it. Files over 1 MB, and code in `build` and `dist`, are only searched for names. Skipped are `.git`, `node_modules`, `vendor`, virtual environments and anything Git ignores. A ZIP upload is limited to 100 MB (300 MB unpacked, 20,000 files).

## Where data is kept

The index is a SQLite database at `.codeatlas/atlas.sqlite`. Delete that folder to start again. `CODEATLAS_DATA` moves it elsewhere.

## Optional language model

Without any configuration, questions are answered from the code graph on your machine.

### GitHub Copilot

Press **Use my Copilot** where you ask a question, or **Sign in** in the header. The first time, CodeAtlas downloads what Copilot needs, about 160 MB, which takes a minute or more. It then asks Copilot one short question to see whether it works for your account, and says why if it does not. `make copilot` downloads the same from a terminal. Copilot becomes the agent behind **Ask AI** and the explanation in **AI Impact**. The numbers and findings in AI Impact still come from fixed rules.

- **Sign-in.** There is no API key. CodeAtlas uses the GitHub account that the `gh` command is signed in with (`gh auth login`). It reads the token for each question and does not keep it. The account needs a Copilot plan, and each question counts towards it. The menu under your picture turns Copilot off.
- **What it may do.** It can look things up in the map and read lines of the project through CodeAtlas. It has no other tools, so it cannot open other files, run commands or change anything.
- **What is sent.** Ask AI sends the question and the code Copilot looks up. AI Impact sends the findings and their source lines, and only after you tick the box.
- **What you see.** An answer that cites code which does not exist is dropped, and the offline answer is shown. The server's log says why.
- **A certain model.** `CODEATLAS_MODEL=copilot/gpt-5 make dev`. Otherwise Copilot chooses.

On the hosted version each visitor is answered by their own Copilot instead, after signing in with GitHub. [HOSTING.md](HOSTING.md) says how to set that up.

### Other models

A local model (llama.cpp server and a GGUF model file):

```bash
uv pip install --python .venv/bin/python -e 'backend[ai]'
```

```bash
LLAMA_SERVER=/path/to/llama-server GGUF_MODEL=/path/to/model.gguf make dev-ai
```

### Groq

The same model as on the public site. It answers **Ask AI** and **Detect impact with AI**.

1. Run `make ai` once. It installs the library that asks models.
2. Make a key at console.groq.com.
3. Put these two lines in a file called `.env` in the project's folder. Git ignores it.

```bash
CODEATLAS_MODEL=groq/openai/gpt-oss-20b
GROQ_API_KEY=your key
```

4. Start `make dev` again. The panel of AI Impact then names the model.

Groq limits how much you may ask. On 28 December 2026 its free plan allowed this model 10 requests and 8,000 tokens a minute, and 100 requests a day. A question takes one to six requests, so that is at least 16 questions a day, shared by everybody who uses the key. One detection uses up to about 8,000 tokens, so leave a minute between two of them. Ask AI waits up to 20 seconds in all for a limit to pass. If the limit is reached, the screen says when to try again.

### Another provider

A hosted model: set `CODEATLAS_MODEL` and your provider's credentials in the environment. This sends the question and the retrieved facts about your code to that provider.

| Setting | Meaning | Default |
| --- | --- | --- |
| `CODEATLAS_DATA` | Index folder | `.codeatlas` |
| `CODEATLAS_PORT` | API port | `8000` |
| `VITE_PORT` | Web app port | `5173` |
| `CODEATLAS_MODEL` | Model name, or `copilot` for GitHub Copilot; unset means graph-only answers | unset |
| `CODEATLAS_API_BASE` | Address of a compatible model endpoint | provider default |
| `CODEATLAS_TOOL_LIMIT` | Graph lookups a model may make for a question, 1 to 8 | `4`, with Copilot `8` |
| `CODEATLAS_TOOL_CALLING` | Set `0` for a model without function calling | `1` |
| `CODEATLAS_MODEL_TIMEOUT` | Seconds to wait for the model | `30`, with Copilot `90` |

## Docker

`docker-compose.yml` defines the API and web app:

```bash
docker compose up --build
```

The Docker setup has not been run on the development machine, so treat it as untested.

## Hosted on Vercel

`api/index.py` serves the hosted version, with accounts and each visitor's projects in private Vercel Blob storage. [HOSTING.md](HOSTING.md) lists what it needs.

| Limit | Value | Why |
| --- | --- | --- |
| ZIP or GitHub download | 60 MB | Memory and time of one request. Larger ZIPs than 4 MB are sent in pieces |
| Map of a project | 60 MB before compression, about 1,000 large Python files | The free plan has 2 GB of memory |
| Storage operations | 2,000 a month on the free plan | Adding a project and opening the page each use at least one. Vercel closes the storage for 30 days when they run out |

**A language model.** Set `CODEATLAS_MODEL` and the provider's key, such as `GROQ_API_KEY`, in the Vercel project. Every visitor's questions then go to that provider with the code they are about, and count towards your key. The Ask panel says so. Without `CODEATLAS_MODEL`, rules answer and nothing is sent.

**Accounts.** A project belongs to the GitHub account that added it. Projects from before there were accounts can be moved into one, once, by signing in with the browser that saved them. The private links of that time no longer work.

**Removing stored projects.** Projects can be removed by their owner. The owner of the Vercel project can see and delete everything under **Storage** in the Vercel dashboard.

## Security

On your own computer the API has no sign-in. By default it blocks repository indexing and uploads, indexing job status, source reads and edits, and file watching. Health and the indexed graph views remain available. For a hosted demo, use a fresh data directory seeded only with public samples. Never mount private repositories or proxy a local development server to the internet.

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

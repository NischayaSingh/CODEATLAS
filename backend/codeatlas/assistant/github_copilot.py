"""GitHub Copilot as the model behind Ask AI and AI Impact.

On one's own computer it answers after signing in (local_account.py), as the account
that the gh command is signed in with. `CODEATLAS_MODEL=copilot` chooses it without
that, `copilot/<name>` a certain model of it. There is no API key.

On the hosted copy each visitor is answered by their own Copilot, once they agreed to
that while signing in. `visitor` holds their token for the length of a request.

The agent starts without any tools, so it cannot read files or run commands. It gets the
lookups handed to `talk` and nothing else.
"""

import asyncio
import errno
import json
import logging
import os
import shutil
import subprocess
import sys
import tomllib
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar, copy_context
from importlib import invalidate_caches
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

LABEL = "GitHub Copilot"
# The server's own log, so that whoever runs it sees why an answer stayed offline.
log = logging.getLogger("uvicorn.error")
# The GitHub token of the visitor who asks. Only the hosted copy sets it.
visitor = ContextVar("visitor", default="")
# A list that the names of the models that answered are added to, for whoever sets one.
answering = ContextVar("answering", default=None)
fetching = Lock()
fetched = set()


def offered():
    """Whether what is needed to ask Copilot is installed."""
    return find_spec("copilot") is not None


def install():
    """Get what `make copilot` gets: the SDK, and the program that it runs on."""
    project = Path(__file__).parents[2] / "pyproject.toml"
    extras = tomllib.loads(project.read_text())["project"]["optional-dependencies"]
    uv = shutil.which("uv")
    pip = [uv, "pip", "install", "--python"] if uv else [sys.executable, "-m", "pip"]
    pip += [sys.executable] if uv else ["install"]
    for command in (
        [*pip, *extras["copilot"]],
        [sys.executable, "-m", "copilot", "download-runtime"],
    ):
        done = subprocess.run(command, capture_output=True, text=True, timeout=1800)
        if done.returncode:
            log.warning("%s was not fetched: %s", LABEL, done.stderr[-2000:])
            raise RuntimeError((done.stderr.strip().splitlines() or ["no reason"])[-1])
    # Python looked for the SDK before, and remembers that it was not there.
    invalidate_caches()


def choice():
    """The file with the account signed in on this computer, and if Copilot is on."""
    return Path(os.getenv("CODEATLAS_DATA", ".codeatlas")) / "account.json"


def here():
    try:
        return json.loads(choice().read_text())
    except (OSError, ValueError):
        return {}


def gh(*asked):
    """What GitHub's own command says. It knows the account of this computer."""
    done = subprocess.run(["gh", *asked], capture_output=True, text=True, timeout=20)
    if done.returncode:
        raise RuntimeError(done.stderr.strip()[:300] or "gh failed")
    return done.stdout.strip()


def model():
    """What answers: the name of a model, or nothing when only rules do."""
    named = os.getenv("CODEATLAS_MODEL", "")
    ours = named.partition("/")[0] == "copilot"
    wanted = True if visitor.get() else here().get("copilot")
    if wanted:
        return named if ours else "copilot"
    # Turned off by hand, which counts for more than how CodeAtlas was started.
    return "" if ours and wanted is False else named


def chosen():
    return model().partition("/")[0] == "copilot"


def silence():
    """What to tell somebody whose question the model left without an answer."""
    text = f"{LABEL if chosen() else 'The AI model'} did not answer, so rules did."
    if visitor.get():
        text += " Your GitHub account needs a Copilot plan with usage left."
    elif chosen():
        text += " The terminal that CodeAtlas runs in says why."
    return text


def talk(instructions, prompt, lookups=(), look_up=None, limit=0, review=None):
    """Copilot's reply. It may call `lookups` up to `limit` times on the way.

    `review` says what is wrong with a reply, which Copilot may then put right once.
    """
    if not visitor.get():
        return asked(instructions, prompt, lookups, look_up, limit, review)
    fetch()
    try:
        return asked(instructions, prompt, lookups, look_up, limit, review)
    except TimeoutError:
        raise
    except OSError:
        # The program did not start, so nothing was asked yet.
        afresh()
        fetch()
        return asked(instructions, prompt, lookups, look_up, limit, review)


def asked(*question):
    # A thread of its own, because some callers already run inside an event loop.
    with ThreadPoolExecutor(max_workers=1) as pool:
        try:
            return pool.submit(
                copy_context().run,
                lambda: asyncio.run(session(*question)),
            ).result()
        except Exception as exc:
            log.warning("%s did not answer: %s: %s", LABEL, type(exc).__name__, exc)
            raise


def bare(home):
    """An environment without the secrets of this server."""
    kept = ("PATH", "LD_LIBRARY_PATH", "LANG", "SSL_CERT_FILE", "SSL_CERT_DIR")
    kept += ("COPILOT_CLI_EXTRACT_DIR", "COPILOT_CLI_DOWNLOAD_BASE_URL")
    return {k: os.environ[k] for k in kept if k in os.environ} | {"HOME": home}


# A server at Vercel may write 500 MB in all, and has to share them with the packages that
# CodeAtlas needs itself. The program is 270 MB with things that are never used here, such
# as one that controls a browser. So leftovers go first, only what an agent without tools
# needs is unpacked, and the one large file goes to the address that is given, if any.
SLIM = """
import shutil, sys
from copilot import _cli_download as get
for left in get.get_cache_dir(get.CLI_VERSION).glob("prebuilds/.runtime-bundle-*"):
    shutil.rmtree(left, ignore_errors=True)
whole = getattr(get, "_hostless_runtime_path", None)
def needed(name, platform):
    path = whole(name, platform)
    keep = path and len(path.parts) == 1
    if keep and (path.name in ("copilot-runtime", "runtime.node") or ".so" in path.name):
        return path
if whole:
    get._hostless_runtime_path = needed
unpack = getattr(get, "_materialize_runtime_bundle", None)
def linked(data, platform, folder):
    # What is written to a link ends up where it leads.
    (folder / "runtime.node").symlink_to(sys.argv[1])
    unpack(data, platform, folder)
if unpack and sys.argv[1:]:
    get._materialize_runtime_bundle = linked
get.ensure_runtime_wrapper()
"""
# What has to be free on the disk to put all of it there.
ROOM = 300 * 10**6
# The large file while it is kept in memory. It is gone once this is closed.
held = []


def runtime_folder():
    folder = os.getenv("COPILOT_CLI_EXTRACT_DIR")
    return Path(folder) if folder else None


def free():
    """How much may still be written where the program goes."""
    folder = runtime_folder() or Path.home()
    while not folder.exists():
        folder = folder.parent
    return shutil.disk_usage(folder).free


def in_memory():
    """An address for a file that takes no room on the disk, where Linux offers that."""
    if not held:
        held.append(os.memfd_create("copilot"))
    return f"/proc/{os.getpid()}/fd/{held[0]}"


def afresh():
    """Throw away the program that Copilot runs on, so that it is fetched once more."""
    with fetching:
        discard()


def discard():
    fetched.clear()
    if folder := runtime_folder():
        shutil.rmtree(folder, ignore_errors=True)
    while held:
        os.close(held.pop())


def fetch():
    """Get the program that Copilot runs on, once for each new server.

    It takes some seconds, which must not count as Copilot being slow. It goes to the
    disk if there is room, and to memory if not. Should it fail for another reason, the
    SDK tries by itself and says what is wrong.
    """
    with fetching:
        if fetched:
            return
        ways = [[]] if free() >= ROOM or not hasattr(os, "memfd_create") else []
        if hasattr(os, "memfd_create"):
            ways.append([in_memory])
        for way in ways:
            said = unpacked([address() for address in way])
            if not said:
                fetched.add(True)
                return
            log.warning("%s was not fetched: %s", LABEL, said[-500:])
            discard()
        if "No space left" in said:
            # The SDK would unpack all of it, which needs even more room.
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))


def unpacked(address):
    """Fetches the program. Says what went wrong, or nothing."""
    with TemporaryDirectory(prefix="copilot-") as home:
        done = subprocess.run(
            [sys.executable, "-c", SLIM, *address],
            env=bare(home) | {"PYTHONPATH": os.pathsep.join(filter(None, sys.path))},
            capture_output=True,
            text=True,
            timeout=150,
        )
    return (done.stderr or "no reason") if done.returncode else ""


@contextmanager
def signed_in():
    """Where Copilot keeps its files, and whose account it uses."""
    token = visitor.get()
    if not token and here().get("copilot"):
        token = gh("auth", "token")
    if token:
        # Nothing of a question stays behind, and nobody else's account steps in.
        with TemporaryDirectory(prefix="copilot-", ignore_cleanup_errors=True) as home:
            yield (
                {"base_directory": home, "env": bare(home)},
                {"github": {"token": token, "use_logged_in_user": False}},
            )
    else:
        home = Path(os.getenv("CODEATLAS_DATA", ".codeatlas")).resolve() / "copilot"
        home.mkdir(parents=True, exist_ok=True)
        yield {"base_directory": str(home)}, {}


def check():
    """See if Copilot serves this account, with the shortest of questions.

    The list of its models does not tell: it is empty for plans that leave the choice
    of a model to GitHub.
    """
    if not talk("Answer with one word.", "Are you there?").strip():
        raise RuntimeError("It gave no answer")


def patience():
    """How many seconds Copilot gets to answer."""
    named = os.getenv("CODEATLAS_MODEL", "").partition("/")[0]
    # The limit was set for the model that is named, which may be a faster one.
    limited = os.getenv("CODEATLAS_MODEL_TIMEOUT") if named in ("", "copilot") else ""
    return float(limited or 90)


async def session(instructions, prompt, lookups, look_up, limit, review):
    from copilot import CopilotClient, RuntimeConnection
    from copilot.tools import Tool, ToolResult

    used = 0

    def answer(call):
        nonlocal used
        used += 1
        found = (
            look_up(call.tool_name, call.arguments)
            if used <= limit
            else {"error": "No lookups are left. Answer from what you have."}
        )
        return ToolResult(text_result_for_llm=json.dumps(found))

    seconds = patience()
    with signed_in() as (place, account):
        # A process of its own: a crash in it must not take CodeAtlas down.
        runtime = RuntimeConnection.for_spawned_stdio(**place)
        async with asyncio.timeout(seconds):
            async with CopilotClient(mode="empty", runtime=runtime, **account) as own:
                async with await own.create_session(
                    model=model().partition("/")[2] or "auto",
                    system_message={"mode": "append", "content": instructions},
                    tools={
                        "definitions": [
                            # They only read the map, so nobody has to allow them.
                            Tool(**spec, handler=answer, skip_permission=True)
                            for spec in lookups
                        ],
                        "available_tools": [
                            f"custom:{spec['name']}" for spec in lookups
                        ],
                    },
                    # GitHub's own tools: never offered to it, so no need to connect.
                    mcp={"disabled_servers": ["github-mcp-server"]},
                ) as talking:
                    # GitHub chooses the model, and how good an answer is depends on it.
                    told = answering.get()

                    def heard(event):
                        name = getattr(event.data, "model", None)
                        if name and "USAGE" in event.type.name:
                            told.append(name)

                    if told is not None:
                        talking.on(heard)

                    async def say(text):
                        reply = await talking.send_and_wait(text, timeout=seconds)
                        return (reply.data.content or "") if reply else ""

                    said = await say(prompt)
                    problem = review(said) if review and said else ""
                    if problem:
                        # Room to look up what it cited without having seen it.
                        used = min(used, limit - 2)
                        said = await say(problem)
    return said

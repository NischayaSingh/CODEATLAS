import asyncio
import hashlib
import logging
import os
import re
import shutil
import stat
import subprocess
import tempfile
import threading
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, UploadFile, WebSocket
from pydantic import BaseModel

from ..workspace_access import WorkspaceRoute, require_workspace_socket
from .aside import BUILT, SEARCHED, noted
from .coverage import SUFFIXES, gap, unread
from .engine import ADAPTERS, SKIP, index
from .store import forget, root_for, roots

router = APIRouter(route_class=WorkspaceRoute)


class Job(BaseModel):
    id: str
    state: str
    message: str
    repo: str = ""
    note: str = ""


class Request(BaseModel):
    path: str = ""
    url: str = ""


jobs: dict[str, Job] = {}
guard = threading.Lock()


def storage():
    path = Path(os.getenv("CODEATLAS_DATA", ".codeatlas")).resolve() / "imports"
    path.mkdir(parents=True, exist_ok=True)
    return path


def folder_name(text):
    """A project name that is safe to use as a folder."""
    return re.sub(r"[^\w.-]+", "-", text).strip(".-")[:80] or "project"


def git_url(text):
    """A clonable address, also from a GitHub page inside the repository."""
    u = urlparse(text)
    if u.scheme != "https" or not u.hostname or u.username or u.password:
        raise ValueError(
            "Enter an HTTPS Git URL, such as https://github.com/owner/project"
        )
    parts = [p for p in u.path.split("/") if p]
    if u.hostname in ("github.com", "www.github.com"):
        return "https://github.com/" + "/".join(parts[:2])
    return text.rstrip("/")


def git(*args):
    """Run Git over HTTPS only, and explain a failure in plain words."""
    try:
        done = subprocess.run(
            [
                "git",
                "-c",
                "protocol.allow=never",
                "-c",
                "protocol.https.allow=always",
                *args,
            ],
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
            capture_output=True,
            text=True,
            errors="replace",
            timeout=150,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError(
            "The download took too long. Clone it yourself, then index the folder."
        ) from exc
    if not done.returncode:
        return done.stdout
    if re.search(r"not found|could not read Username|Authentication", done.stderr):
        raise ValueError(
            "That repository does not exist or is private. If it is private, "
            "clone it yourself, then index the folder."
        )
    reasons = [x for x in done.stderr.splitlines() if x.startswith(("fatal", "error"))]
    raise ValueError("Git: " + (reasons or ["the command failed"])[-1])


def checkout(url):
    """Download a repository, or bring an earlier download up to date."""
    url = git_url(url)
    # The folder carries the project's name, because the app shows it.
    key = hashlib.sha256(url.encode()).hexdigest()[:16]
    name = folder_name(url.rsplit("/", 1)[-1].removesuffix(".git"))
    target = storage() / ("git-" + key) / name
    if not target.exists():
        with tempfile.TemporaryDirectory(dir=storage()) as tmp:
            dest = Path(tmp) / "checkout"
            git("clone", "--depth", "300", "--", url, str(dest))
            target.parent.mkdir(exist_ok=True)
            dest.rename(target)
        return target, ""
    here = ("-C", str(target))
    if git(*here, "status", "--porcelain", "--untracked-files=no").strip():
        return target, "You edited this copy, so new commits were not downloaded."
    try:
        git(*here, "fetch", "--depth", "300", "origin", "HEAD")
        git(*here, "reset", "--hard", "FETCH_HEAD")
    except ValueError as exc:
        return target, f"New commits could not be downloaded. {exc}"
    return target, ""


def local_folder(text):
    root = Path(text).expanduser()
    if not root.is_dir():
        raise ValueError(f"There is no folder at {text}")
    return root


MEDIA = re.compile(
    r"\.(png|jpe?g|gif|webp|avif|bmp|tiff?|ico|icns|psd|svg|mp[34]|m4[av]|mov|avi|webm|ogg"
    r"|wav|flac|woff2?|ttf|otf|eot|pdf|docx?|xlsx?|pptx?|zip|gz|tgz|bz2|xz|7z|rar|jar|war"
    r"|exe|dll|so|dylib|class|o|a|wasm|map|csv|parquet|sqlite3?|db|bin|dat|pkl|onnx|pt)$",
    re.IGNORECASE,
)


def useful(name):
    """Whether a file in an archive can matter to a map of the code."""
    path = PurePosixPath(name)
    # Git history helps on a computer that has Git, which the hosted version lacks.
    left_out = SKIP if os.getenv("VERCEL") else SKIP - {".git"}
    return not (
        # macOS adds these next to the real files.
        path.parts[:1] == ("__MACOSX",)
        or path.name.startswith("._")
        or left_out.intersection(path.parts)
        or MEDIA.search(name)
        and ".git" not in path.parts
    )


def searched(files, room):
    """Code in folders for build output, as far as there is room for it.

    It does not get into the map, but it can use what is in there.
    """
    found = []
    for f in files:
        path = PurePosixPath(f.filename)
        within = BUILT.intersection(path.parts[:-1])
        rest = [p for p in path.parts if p not in BUILT]
        if (
            within
            and path.suffix.lower() in {*SUFFIXES, *ADAPTERS}
            and not SKIP.intersection(rest)
            and useful("/".join(rest))
            and f.file_size <= SEARCHED
            and len(found) < 2_000
        ):
            room -= f.file_size
            if room < 0:
                break
            found.append(f)
    return found


def extract(archive, root):
    with zipfile.ZipFile(archive) as z:
        files = [f for f in z.infolist() if useful(f.filename)]
        size = sum(f.file_size for f in files)
        if len(files) > 20000 or size > 300_000_000:
            raise ValueError("Archive exceeds import limits")
        files += searched(z.infolist(), min(60_000_000, 300_000_000 - size))
        for f in files:
            p = (root / f.filename).resolve()
            if not p.is_relative_to(root):
                raise ValueError("Unsafe archive entry")
            # A symbolic link could point outside the project. What it points to
            # inside is read under its own name.
            if f.is_dir() or stat.S_ISLNK(f.external_attr >> 16):
                continue
            p.parent.mkdir(parents=True, exist_ok=True)
            with z.open(f) as src, p.open("wb") as dst:
                shutil.copyfileobj(src, dst)
    children = list(root.iterdir())
    return children[0] if len(children) == 1 and children[0].is_dir() else root


def nothing_to_read(graph):
    found = unread(graph.skipped)
    return "No files in a language that CodeAtlas reads were found there" + (
        f". It has {found}, which CodeAtlas cannot read yet." if found else "."
    )


def submit(request, archive=None, name=""):
    key = uuid.uuid4().hex

    def update(state, message, repo="", note=""):
        jobs[key] = Job(id=key, state=state, message=message, repo=repo, note=note)

    update("queued", "Waiting for indexer")

    def work():
        note = ""
        try:
            with guard:
                update("running", "Reading repository")
                address = request.url.strip() or request.path.strip().strip("'\"")
                if archive:
                    root = storage() / key / folder_name(name)
                    root.mkdir(parents=True)
                    root = extract(archive, root)
                elif not address:
                    raise ValueError("Enter a repository path")
                elif request.url or re.match(r"\w+://|git@", address):
                    root, note = checkout(address)
                elif re.match(r"(www\.)?(github|gitlab)\.com/", address):
                    root, note = checkout("https://" + address)
                else:
                    root = local_folder(address)
                update("running", "Parsing and resolving source")
                listed = root.resolve() in roots()
                g = index(root)
                if not g.sources:
                    if listed:
                        raise ValueError(
                            nothing_to_read(g) + " The map stays as it was."
                        )
                    forget(g.id)
                    raise ValueError(nothing_to_read(g))
                said = [note, gap(g.skipped, len(g.sources)), noted(g.aside)]
                note = " ".join(filter(None, said))
                update("done", f"Indexed {len(g.sources)} files", g.id, note)
        except (ValueError, OSError, zipfile.BadZipFile) as exc:
            update("failed", str(exc))
        except Exception as exc:  # a job must always end, or the page waits forever
            logging.exception("Indexing failed")
            update("failed", f"Indexing failed: {type(exc).__name__}: {exc}")
        finally:
            if archive:
                archive.unlink(missing_ok=True)
                if jobs[key].state == "failed":
                    shutil.rmtree(storage() / key, ignore_errors=True)

    thread = threading.Thread(target=work, daemon=True)
    initial = jobs[key]
    thread.start()
    return initial


@router.post("/repos")
def start(body: Request) -> Job:
    return submit(body)


@router.post("/repos/upload")
async def upload(file: UploadFile) -> Job:
    with tempfile.NamedTemporaryFile(dir=storage(), delete=False) as dst:
        path = Path(dst.name)
        try:
            while block := await file.read(1024 * 1024):
                if dst.tell() + len(block) > 100_000_000:
                    raise HTTPException(413, "Maximum upload is 100 MB")
                dst.write(block)
        except BaseException:
            path.unlink(missing_ok=True)
            raise
    return submit(Request(), path, Path(file.filename or "").stem)


@router.post("/repos/{repo}/refresh")
def refresh(repo: str) -> Job:
    """Read a project again, with the newest commits if it was downloaded."""
    try:
        root = root_for(repo)
    except KeyError as exc:
        raise HTTPException(404, "Repository not indexed") from exc
    if root.parent.name.startswith("git-") and root.is_relative_to(storage()):
        address = subprocess.run(
            ["git", "-C", str(root), "remote", "get-url", "origin"],
            capture_output=True,
            text=True,
            check=False,
        ).stdout.strip()
        if address:
            return submit(Request(url=address))
    return submit(Request(path=str(root)))


@router.delete("/repos/{repo}", status_code=204)
def remove(repo: str) -> None:
    """Take a project out of CodeAtlas.

    A folder it was pointed at stays as it is. A copy that CodeAtlas downloaded or
    unpacked is deleted, unless another project is inside it.
    """
    with guard:
        try:
            root = root_for(repo)
        except KeyError as exc:
            raise HTTPException(404, "Repository not indexed") from exc
        forget(repo)
        home = storage()
        if root != home and root.is_relative_to(home):
            copy = home / root.relative_to(home).parts[0]
            if not any(r.is_relative_to(copy) for r in roots()):
                shutil.rmtree(copy, ignore_errors=True)


@router.get("/jobs/{key}")
def status(key: str) -> Job:
    if key not in jobs:
        raise HTTPException(404, "Unknown indexing job")
    return jobs[key]


@router.websocket("/ws/jobs/{key}", dependencies=[Depends(require_workspace_socket)])
async def progress(ws: WebSocket, key: str):
    await ws.accept()
    while key in jobs:
        job = jobs[key]
        await ws.send_json(job.model_dump())
        if job.state in {"done", "failed"}:
            break
        await asyncio.sleep(0.25)
    await ws.close()

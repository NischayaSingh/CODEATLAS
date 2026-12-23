import asyncio
import hashlib
import os
import shutil
import stat
import subprocess
import tempfile
import threading
import uuid
import zipfile
from pathlib import Path
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, UploadFile, WebSocket
from pydantic import BaseModel

from ..workspace_access import WorkspaceRoute, require_workspace_socket
from .engine import index

router = APIRouter(route_class=WorkspaceRoute)


class Job(BaseModel):
    id: str
    state: str
    message: str
    repo: str = ""


class Request(BaseModel):
    path: str = ""
    url: str = ""


jobs: dict[str, Job] = {}
guard = threading.Lock()


def storage():
    path = Path(os.getenv("CODEATLAS_DATA", ".codeatlas")).resolve() / "imports"
    path.mkdir(parents=True, exist_ok=True)
    return path


def extract(archive, root):
    with zipfile.ZipFile(archive) as z:
        files = z.infolist()
        if len(files) > 20000 or sum(f.file_size for f in files) > 300_000_000:
            raise ValueError("Archive exceeds import limits")
        for f in files:
            p = (root / f.filename).resolve()
            if not p.is_relative_to(root) or stat.S_ISLNK(f.external_attr >> 16):
                raise ValueError("Unsafe archive entry")
            if f.is_dir():
                continue
            p.parent.mkdir(parents=True, exist_ok=True)
            with z.open(f) as src, p.open("wb") as dst:
                shutil.copyfileobj(src, dst)
    children = list(root.iterdir())
    return children[0] if len(children) == 1 and children[0].is_dir() else root


def submit(request, archive=None):
    key = uuid.uuid4().hex

    def update(state, message, repo=""):
        jobs[key] = Job(id=key, state=state, message=message, repo=repo)

    update("queued", "Waiting for indexer")

    def work():
        try:
            with guard:
                update("running", "Reading repository")
                if archive:
                    root = storage() / key
                    root.mkdir()
                    root = extract(archive, root)
                elif request.url:
                    u = urlparse(request.url)
                    if (
                        u.scheme != "https"
                        or not u.hostname
                        or u.username
                        or u.password
                    ):
                        raise ValueError("Enter an HTTPS Git URL")
                    target = (
                        storage()
                        / hashlib.sha256(request.url.encode()).hexdigest()[:16]
                    )
                    if not target.exists():
                        with tempfile.TemporaryDirectory(dir=storage()) as tmp:
                            dest = Path(tmp) / "checkout"
                            subprocess.run(
                                [
                                    "git",
                                    "-c",
                                    "protocol.allow=never",
                                    "-c",
                                    "protocol.https.allow=always",
                                    "clone",
                                    "--depth",
                                    "300",
                                    "--",
                                    request.url,
                                    str(dest),
                                ],
                                env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
                                capture_output=True,
                                timeout=150,
                                check=True,
                            )
                            dest.rename(target)
                    root = target
                else:
                    if not request.path.strip():
                        raise ValueError("Enter a repository path")
                    root = Path(request.path).expanduser()
                update("running", "Parsing and resolving source")
                g = index(root)
                update("done", f"Indexed {len(g.sources)} files", g.id)
        except (
            ValueError,
            OSError,
            subprocess.SubprocessError,
            zipfile.BadZipFile,
        ) as exc:
            update("failed", str(exc))
        finally:
            if archive:
                archive.unlink(missing_ok=True)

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
    return submit(Request(), path)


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

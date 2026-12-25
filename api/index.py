import gzip
import hashlib
import os
import re
import secrets
import sys
import tempfile
import zipfile
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request, UploadFile
from vercel.blob.sync import delete_blob, put_blob

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
os.environ["CODEATLAS_DATA"] = "/tmp/codeatlas"
from codeatlas.api import app as backend
from codeatlas.indexing.coverage import gap
from codeatlas.indexing.engine import index
from codeatlas.indexing.ingest import Job, extract, nothing_to_read
from codeatlas.indexing.ingest import Request as ImportRequest
from codeatlas.indexing.store import saved, workspace

app = FastAPI()


@app.middleware("http")
async def session(request: Request, call_next):
    key = request.cookies.get("atlas", "")
    if not re.fullmatch("[a-f0-9]{64}", key):
        key = secrets.token_hex(32)
    workspace.set(hashlib.sha256(key.encode()).hexdigest())
    response = await call_next(request)
    response.set_cookie(
        "atlas", key, secure=True, httponly=True, samesite="lax", max_age=31536000
    )
    response.headers["Cache-Control"] = "private, no-store"
    return response


def save(blocks, name, address=""):
    # The first half of a project's id says which repository it came from, so that
    # importing it again replaces the earlier copy.
    origin = hashlib.sha256(address.lower().encode()).hexdigest()[:8]
    earlier = [p for key, _, p in saved() if address and key.startswith(origin)]
    with tempfile.TemporaryDirectory() as directory:
        archive = Path(directory) / "upload.zip"
        with archive.open("wb") as output:
            for block in blocks:
                if output.tell() + len(block) > 20_000_000:
                    raise HTTPException(413, "Repository ZIP exceeds 20 MB")
                output.write(block)
        root = Path(directory).resolve() / "repository"
        root.mkdir()
        try:
            folder = extract(archive, root)
            graph = index(folder, persist=False)
        except (ValueError, OSError, zipfile.BadZipFile) as exc:
            raise HTTPException(400, "Cannot read repository ZIP") from exc
        if not graph.sources:
            raise HTTPException(422, nothing_to_read(graph))
        graph.name = name
        graph.id = (origin if address else secrets.token_hex(4)) + secrets.token_hex(4)
        if len(graph.model_dump_json(include={"nodes", "edges"}).encode()) > 4_400_000:
            raise HTTPException(
                413, "Map too large for Vercel. Upload a smaller project."
            )
        put_blob(
            f"{workspace.get()}/{graph.id}/{name}.gz",
            gzip.compress(graph.model_dump_json().encode()),
            access="private",
        )
        if earlier:
            delete_blob(earlier)
        return Job(
            id=graph.id,
            repo=graph.id,
            state="done",
            message=f"Indexed {len(graph.sources)} files",
            note=gap(graph.skipped, len(graph.sources)),
        )


@app.delete("/api/repos/{repo}", status_code=204)
def remove(repo: str) -> None:
    paths = [path for key, _, path in saved() if key == repo]
    if not paths:
        raise HTTPException(404, "Repository not indexed")
    delete_blob(paths)


@app.post("/api/repos/upload")
def upload(file: UploadFile):
    name = (
        re.sub(r"[^a-zA-Z0-9_.-]", "_", Path(file.filename or "").stem)[:80].strip(".")
        or "upload"
    )
    return save(iter(lambda: file.file.read(65536), b""), name)


@app.post("/api/repos")
def github(body: ImportRequest):
    # Also accept a link without https:// or to a page inside the repository.
    match = re.fullmatch(
        r"(?:https://)?(?:www\.)?github\.com/([\w-]+)/([\w.-]+)(?:[/?#].*)?",
        body.url.strip(),
    )
    if not match or body.path:
        raise HTTPException(400, "Enter a public GitHub repository URL or upload a ZIP")
    owner, name = match.groups()
    name = name.removesuffix(".git")
    if not name.strip("."):
        raise HTTPException(400, "Invalid repository name")
    try:
        return download(owner, name)
    except httpx.HTTPError as exc:
        raise HTTPException(502, "GitHub download failed. Try a ZIP file.") from exc


def download(owner, name):
    with httpx.stream(
        "GET", f"https://codeload.github.com/{owner}/{name}/zip/HEAD", timeout=30
    ) as response:
        if response.status_code != 200:
            raise HTTPException(400, "Cannot download repository. Try uploading a ZIP.")
        return save(response.iter_bytes(), name, f"github.com/{owner}/{name}")


app.mount("/api", backend)

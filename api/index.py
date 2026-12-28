import hashlib
import io
import os
import re
import secrets
import sys
import tempfile
import zipfile
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.middleware.gzip import GZipMiddleware
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool
from vercel.blob.sync import delete_blob, get_blob, put_blob, query_blobs

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
os.environ["CODEATLAS_DATA"] = "/tmp/codeatlas"
# Prices of models are of no use here, and fetching them would delay the first answer.
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
from codeatlas.api import app as backend
from codeatlas.api import source
from codeatlas.indexing.coverage import gap
from codeatlas.indexing.engine import index
from codeatlas.indexing.ingest import Job, extract, nothing_to_read
from codeatlas.indexing.ingest import Request as ImportRequest
from codeatlas.indexing.samples import HERE, SAMPLES, ready
from codeatlas.indexing.store import keep, listed, saved, workspace
from codeatlas.workbench import OFFERED

app = FastAPI()
KEY = re.compile("[a-f0-9]{64}")
# Vercel refuses a request over 4.5 MB, so a larger ZIP arrives in pieces.
PIECE = 4_200_000
LARGEST = 60_000_000
# Larger maps would not fit in the memory of the free plan.
LARGEST_MAP = 60_000_000


@app.middleware("http")
async def session(request: Request, call_next):
    key = request.cookies.get("atlas", "")
    if not KEY.fullmatch(key):
        key = secrets.token_hex(32)
    workspace.set(owner(key))
    request.state.key = key
    response = await call_next(request)
    key = request.state.key
    response.set_cookie(
        "atlas", key, secure=True, httponly=True, samesite="lax", max_age=31536000
    )
    response.headers["Cache-Control"] = "private, no-store"
    return response


# A map is mostly repeated words. Compressed, and sent as it is compressed, it is
# not held to the 4.5 MB that Vercel allows for an answer sent in one go.
app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=6)


def owner(key):
    return hashlib.sha256(key.encode()).hexdigest()


class Access(BaseModel):
    key: str


@app.get("/api/access")
def access(request: Request) -> Access:
    """The key to this browser's projects, for a link that opens them elsewhere."""
    return Access(key=request.state.key)


@app.put("/api/access", status_code=204)
def move_in(body: Access, request: Request) -> None:
    """Show another browser's projects in this one from now on."""
    if not KEY.fullmatch(body.key):
        raise HTTPException(400, "That link is not complete. Copy it again.")
    workspace.set(owner(body.key))
    if not saved():
        raise HTTPException(404, "There are no projects behind that link any more.")
    request.state.key = body.key


def save(blocks, name, address="", known=""):
    with tempfile.TemporaryDirectory() as directory:
        archive = Path(directory) / "upload.zip"
        with archive.open("wb") as output:
            for block in blocks:
                if output.tell() + len(block) > LARGEST:
                    raise HTTPException(
                        413, f"Repository ZIP exceeds {LARGEST // 1_000_000} MB"
                    )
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
        return enter(graph, name, address, known)


def enter(graph, name, address="", known=""):
    """Store the map of a project for this visitor."""
    # The first half of a project's id says which repository it came from, so that
    # importing it again replaces the earlier copy. Saved versions begin with a v.
    known = known or address
    origin = hashlib.sha256(known.lower().encode()).hexdigest()[:8]
    earlier = [p for key, _, p in saved() if known and key.startswith(origin)]
    graph.name = name
    graph.origin = address
    graph.id = (origin if known else secrets.token_hex(4)) + secrets.token_hex(4)
    if len(graph.model_dump_json(include={"nodes", "edges"})) > LARGEST_MAP:
        raise HTTPException(
            413,
            "This project's map is too large for the hosted version. Add one of "
            "its folders as a ZIP, or run CodeAtlas on your computer.",
        )
    keep(f"{workspace.get()}/{graph.id}/{name}.gz", graph)
    if earlier:
        drop(earlier)
    return Job(
        id=graph.id,
        repo=graph.id,
        state="done",
        message=f"Indexed {len(graph.sources)} files",
        note=gap(graph.skipped, len(graph.sources)),
    )


def drop(paths):
    delete_blob(paths)
    listed.pop(workspace.get(), None)


@app.delete("/api/repos/{repo}", status_code=204)
def remove(repo: str) -> None:
    paths = [path for key, _, path in saved() if key == repo]
    if not paths:
        raise HTTPException(404, "Repository not indexed")
    drop(paths)


def title(filename):
    stem = re.sub(r"[^a-zA-Z0-9_.-]", "_", Path(filename).stem)[:80].strip(".")
    return stem or "upload"


@app.post("/api/repos/upload")
def upload(file: UploadFile):
    return save(iter(lambda: file.file.read(65536), b""), title(file.filename or ""))


class Pieces(BaseModel):
    name: str
    count: int


def pieces(upload):
    if not re.fullmatch("[a-f0-9]{32}", upload):
        raise HTTPException(400, "Unknown upload")
    # Outside the visitor's folder, so that a piece is never listed as a project.
    return f"pieces/{workspace.get()}/{upload}/"


@app.put("/api/uploads/{upload}/{number}", status_code=204)
async def piece(upload: str, number: int, request: Request) -> None:
    """One part of a ZIP that is too large for a single request."""
    place = pieces(upload)
    if not 0 <= number < LARGEST // PIECE + 1:
        raise HTTPException(413, f"Repository ZIP exceeds {LARGEST // 1_000_000} MB")
    data = await request.body()
    if not 0 < len(data) <= PIECE:
        raise HTTPException(413, "That part of the upload has the wrong size")
    await run_in_threadpool(
        put_blob, f"{place}{number:02}", data, access="private", allow_overwrite=True
    )


@app.post("/api/uploads/{upload}")
def assemble(upload: str, body: Pieces) -> Job:
    """Read a ZIP once all its parts have arrived, and delete the parts."""
    place = pieces(upload)
    if not 0 < body.count <= LARGEST // PIECE + 1:
        raise HTTPException(400, "Unknown upload")

    def parts():
        for n in range(body.count):
            try:
                yield get_blob(f"{place}{n:02}", access="private").body
            except Exception as exc:
                raise HTTPException(
                    400, "Part of the ZIP did not arrive. Try the upload again."
                ) from exc

    try:
        return save(parts(), title(body.name))
    finally:
        # Also what an upload that was broken off earlier left behind.
        left = [b.pathname for b in query_blobs(prefix=f"pieces/{workspace.get()}/")]
        if left:
            delete_blob(left)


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


@app.post("/api/repos/sample")
def sample(name: str = "sample-shop") -> Job:
    """A project that comes with CodeAtlas, as this visitor's own copy."""
    if name not in SAMPLES:
        raise HTTPException(404, "There is no such sample")
    chosen = SAMPLES[name]
    # A large one brings its map along, as reading it takes a while.
    if chosen.large and (graph := ready(chosen)):
        return enter(graph, chosen.name, known="codeatlas:" + name)
    if name != "sample-shop":
        data = (HERE / f"{chosen.name}.zip").read_bytes()
        return save([data], chosen.name, known="codeatlas:" + name)
    shop, packed = HERE / "shop", io.BytesIO()
    with zipfile.ZipFile(packed, "w") as z:
        for file in sorted(shop.rglob("*")):
            if file.is_file() and file.suffix != ".pyc":
                z.write(file, "shop/" + file.relative_to(shop).as_posix())
    return save([packed.getvalue()], chosen.name, known="codeatlas:sample")


# The backend refuses source reads unless it runs on the reader's own computer. Here
# each visitor sees only the projects of their own key, so they may read them. Edits
# of a project itself stay refused; drafts are kept as a version of their own.
app.get("/api/source")(source)
for address, answer, method in OFFERED:
    app.add_api_route("/api" + address, answer, methods=[method])
app.mount("/api", backend)

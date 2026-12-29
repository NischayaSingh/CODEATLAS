"""Bringing projects into the hosted copy: from GitHub, as a ZIP, or from a sample."""

import re
import tempfile
import zipfile
from pathlib import Path

import httpx
from fastapi import APIRouter, HTTPException, Request, UploadFile
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from ..indexing.aside import noted
from ..indexing.coverage import gap
from ..indexing.engine import index
from ..indexing.ingest import Job, extract, nothing_to_read
from ..indexing.ingest import Request as ImportRequest
from ..indexing.samples import SAMPLES
from ..indexing.store import load
from . import projects, signin
from .projects import digest, signed_in

# Vercel refuses a request over 4.5 MB, so a larger ZIP arrives in pieces.
PIECE = 4_200_000
LARGEST = 60_000_000
# Larger maps would not fit in the memory of the free plan.
LARGEST_MAP = 60_000_000
router = APIRouter(prefix="/api")


def save(blocks, name, address="", known=""):
    signed_in()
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
        graph.name = name
        graph.origin = address
        if len(graph.model_dump_json(include={"nodes", "edges"})) > LARGEST_MAP:
            raise HTTPException(
                413,
                "This project's map is too large for the hosted version. Add one of "
                "its folders as a ZIP, or run CodeAtlas on your computer.",
            )
        return added(projects.add(graph, known or address))


def added(graph):
    return Job(
        id=graph.id,
        repo=graph.id,
        state="done",
        message=f"Indexed {len(graph.sources)} files",
        note=" ".join(
            filter(None, [gap(graph.skipped, len(graph.sources)), noted(graph.aside)])
        ),
    )


def title(filename):
    stem = re.sub(r"[^a-zA-Z0-9_.-]", "_", Path(filename).stem)[:80].strip(".")
    return stem or "upload"


@router.post("/repos/upload")
def upload(file: UploadFile) -> Job:
    signed_in()
    return save(iter(lambda: file.file.read(65536), b""), title(file.filename or ""))


class Pieces(BaseModel):
    name: str
    count: int


def pieces(upload):
    person = signed_in()
    if not re.fullmatch("[a-f0-9]{32}", upload):
        raise HTTPException(400, "Unknown upload")
    return f"pieces/{digest(person)}/{upload}/"


@router.put("/uploads/{upload}/{number}", status_code=204)
async def piece(upload: str, number: int, request: Request) -> None:
    """One part of a ZIP that is too large for a single request."""
    from vercel.blob.sync import put_blob

    place = pieces(upload)
    if not 0 <= number < LARGEST // PIECE + 1:
        raise HTTPException(413, f"Repository ZIP exceeds {LARGEST // 1_000_000} MB")
    data = await request.body()
    if not 0 < len(data) <= PIECE:
        raise HTTPException(413, "That part of the upload has the wrong size")
    await run_in_threadpool(
        put_blob, f"{place}{number:02}", data, access="private", allow_overwrite=True
    )


@router.post("/uploads/{upload}")
def assemble(upload: str, body: Pieces) -> Job:
    """Read a ZIP once all its parts have arrived, and delete the parts."""
    from vercel.blob.sync import delete_blob, get_blob, query_blobs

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
        mine = f"pieces/{digest(signed_in())}/"
        left = [b.pathname for b in query_blobs(prefix=mine)]
        if left:
            delete_blob(left)


@router.post("/repos")
def github(body: ImportRequest) -> Job:
    signed_in()
    # Also accept a link without https:// or to a page inside the repository.
    match = re.fullmatch(
        r"(?:https://)?(?:www\.)?github\.com/([\w-]+)/([\w.-]+)(?:[/?#].*)?",
        body.url.strip(),
    )
    if not match or body.path:
        raise HTTPException(400, "Enter a GitHub repository URL or upload a ZIP")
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
            found = "There is no public repository at that address."
            if not signin.installable():
                raise HTTPException(400, found + " Upload it as a ZIP instead.")
            raise HTTPException(
                400,
                # The screen offers to ask GitHub for this one.
                {"message": found, "repository": f"{owner}/{name}"},
            )
        return save(response.iter_bytes(), name, f"github.com/{owner}/{name}")


def private(repository, token):
    """A repository that GitHub lets this token read. The token is not kept.

    It gets no address to compare versions with, as those are read without a token.
    """
    with httpx.stream(
        "GET",
        f"{signin.API}/repos/{repository}/zipball",
        headers={"Authorization": "Bearer " + token},
        # GitHub answers with another host. httpx does not send it the token.
        follow_redirects=True,
        timeout=30,
    ) as response:
        if response.status_code in (401, 403, 404):
            raise HTTPException(404, "CodeAtlas was not given access to it on GitHub.")
        if response.status_code != 200:
            raise HTTPException(502, "The download from GitHub failed.")
        name = title(repository.split("/")[1] + ".zip")
        return save(response.iter_bytes(), name, known=f"github.com/{repository}")


@router.post("/repos/sample")
def sample(name: str = "sample-shop") -> Job:
    """A sample as a project of one's own."""
    signed_in()
    if name not in SAMPLES:
        raise HTTPException(404, "There is no such sample")
    return added(projects.own_copy(load(name)))


@router.delete("/repos/{repo}", status_code=204)
def remove(repo: str) -> None:
    projects.delete(repo)

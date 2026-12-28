"""Requests of the AI Impact screen. The hosted copy adds them under its own rules."""

import difflib
import shutil
from collections import OrderedDict, defaultdict
from pathlib import Path
from threading import Lock

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from .analysis import wording
from .analysis.drafts import (
    Analysis,
    Drafts,
    Explanation,
    Outdated,
    Refused,
    accepted,
    analyse,
)
from .analysis.meaning import mistake
from .indexing.engine import index
from .indexing.ingest import Job, storage, submit
from .indexing.ingest import Request as ImportRequest
from .indexing.store import load, root_for, workspace
from .indexing.versions import (
    Version,
    patch_of,
    save_hosted,
    save_local,
    versions,
)
from .workspace_access import WorkspaceRoute

SAMPLE = Path(__file__).parent / "samples" / "shop"
SAMPLE_NAME = "sample-shop"

turns = OrderedDict()
taking = Lock()
queues = defaultdict(Lock)


def project(repo):
    try:
        return load(repo)
    except KeyError as exc:
        raise HTTPException(404, "Repository not indexed") from exc


def rules(g):
    """The project's own rules on what may use what."""
    if text := g.sources.get(".codeatlas.yml") or g.settings.get(".codeatlas.yml"):
        return text
    if workspace.get():
        return ""
    try:
        return (root_for(g.id) / ".codeatlas.yml").read_text(encoding="utf-8")
    except (OSError, KeyError, UnicodeError):
        return ""


def refusal(exc):
    return HTTPException(409 if isinstance(exc, Outdated) else 400, str(exc))


def analyze(body: Drafts) -> Analysis:
    """What unsaved edits could do to the rest of the project. Nothing is stored."""
    g = project(body.repo)
    page = (workspace.get(), body.page)
    if not body.page:
        return examined(g, body)
    with taking:
        turn = turns[page] = turns.pop(page, 0) + 1
        while len(turns) > 500:
            queues.pop(turns.popitem(last=False)[0], None)
        queue = queues[page]
    with queue:
        # Somebody who types on has no use for what an earlier pause asked.
        if turns.get(page, turn) != turn:
            raise HTTPException(409, "A newer edit took the place of this request")
        return examined(g, body)


def examined(g, body):
    try:
        return analyse(g, body.files, rules(g))
    except Refused as exc:
        raise refusal(exc) from exc


def unified(before, after):
    """A patch that git apply accepts, for {path: text} before and after."""
    parts = []
    for path in sorted(after):
        a, b = before[path], after[path]
        if a == b:
            continue
        parts.append(f"diff --git a/{path} b/{path}\n")
        for row in difflib.unified_diff(
            a.splitlines(True), b.splitlines(True), "a/" + path, "b/" + path
        ):
            parts.append(row)
            if not row.endswith("\n"):
                parts.append("\n\\ No newline at end of file\n")
    return "".join(parts)


def changes(body):
    g = project(body.repo)
    try:
        texts = accepted(g, body.files)
    except Refused as exc:
        raise refusal(exc) from exc
    if not texts:
        raise HTTPException(400, "There are no edits yet")
    return g, texts, unified(g.sources, texts)


def patch(body: Drafts) -> Response:
    """The edits as a unified patch."""
    return Response(changes(body)[2], media_type="text/x-diff")


def saved_patch(repo: str) -> Response:
    """The edits that a saved version was made with."""
    project(repo)
    text = patch_of(repo)
    if not text:
        raise HTTPException(404, "This project was not saved from an edit")
    return Response(text, media_type="text/x-diff")


class Saved(BaseModel):
    id: str
    name: str


def save(body: Drafts) -> Saved:
    """Keep the edits as a new version of the project. The original stays as it is."""
    g, texts, text = changes(body)
    for path, new in texts.items():
        wrong = mistake(path, new, g.sources[path])
        # A file that was broken already may stay so, to be repaired in steps.
        if wrong and not mistake(path, g.sources[path], g.sources[path]):
            raise HTTPException(400, f"Not saved: {path}, line {wrong[0]}: {wrong[1]}")
    if workspace.get():
        given = g.model_copy(update={"sources": {**g.sources, **texts}})
        new = save_hosted(g, index(None, given=given), text)
        return Saved(id=new.id, name=new.name)
    try:
        new, name = save_local(g, texts, text)
    except (OSError, ValueError) as exc:
        raise HTTPException(400, f"Not saved: {exc}") from exc
    return Saved(id=new.id, name=name)


def history(repo: str) -> list[Version]:
    """A project and its saved versions, whichever of them is asked about."""
    project(repo)
    return versions(repo)


class Assistant(BaseModel):
    model: str  # empty when none is set up


def assistant() -> Assistant:
    """Which language model an explanation would be asked from."""
    return Assistant(model=wording.destination())


class Wording(Drafts):
    # Whether the reader agreed to send lines of this code to the model.
    consent: bool = False


def explain(body: Wording) -> Explanation:
    """The analysis in sentences, from a language model only with consent."""
    return wording.explanation(examined(project(body.repo), body), body.consent)


def sample() -> Job:
    """Add the small shop that comes with CodeAtlas, to try things out on."""
    # Not the original, so that nothing changes a part of CodeAtlas itself.
    target = storage() / ("5a" * 16) / SAMPLE_NAME
    if not target.exists():
        shutil.copytree(
            SAMPLE, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
        )
    return submit(ImportRequest(path=str(target)))


OFFERED = [
    ("/drafts/analyze", analyze, "POST"),
    ("/drafts/patch", patch, "POST"),
    ("/drafts/save", save, "POST"),
    ("/drafts/explain", explain, "POST"),
    ("/drafts/assistant", assistant, "GET"),
    ("/repos/{repo}/versions", history, "GET"),
    ("/repos/{repo}/patch", saved_patch, "GET"),
]

router = APIRouter(route_class=WorkspaceRoute)
for address, answer, method in OFFERED:
    router.add_api_route(address, answer, methods=[method])
router.add_api_route("/repos/sample", sample, methods=["POST"])

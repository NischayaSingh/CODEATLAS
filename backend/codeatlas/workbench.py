"""Requests of the AI Impact screen. The hosted copy adds them under its own rules."""

import difflib
import hashlib
import logging
import tempfile
from collections import OrderedDict, defaultdict
from pathlib import Path
from threading import Lock
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from .analysis import wording
from .analysis.detect import Detection, detect
from .analysis.drafts import (
    Analysis,
    Baseline,
    Drafts,
    Explanation,
    Outdated,
    Refused,
    accepted,
    analyse,
    baseline,
)
from .analysis.meaning import mistake
from .analysis.mending import Mending, mend
from .analysis.newtest import NewTest, Predicted, write_test
from .analysis.syntax import Syntax, check
from .analysis.versus import compare
from .indexing.engine import index
from .indexing.ingest import Job, submit
from .indexing.ingest import Request as ImportRequest
from .indexing.samples import SAMPLES, folder, shop_version, unpack
from .indexing.store import load, repos, root_for, workspace
from .indexing.versions import Version, counted, patch_of, save_local, versions
from .workspace_access import WorkspaceRoute

log = logging.getLogger("uvicorn.error")
turns = OrderedDict()
taking = Lock()
queues = defaultdict(Lock)


def project(repo):
    try:
        return load(repo)
    except KeyError as exc:
        raise HTTPException(404, "Repository not indexed") from exc


def editable(repo):
    """The project, for someone who may try edits of it."""
    if workspace.get():
        from .hosted.projects import may_draft

        may_draft(repo)
    return project(repo)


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
    g = editable(body.repo)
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
        found = analyse(g, body.files, rules(g), body.watch)
    except Refused as exc:
        raise refusal(exc) from exc
    syntax = found.syntax.model_copy(update={"revision": body.revision})
    return found.model_copy(update={"revision": body.revision, "syntax": syntax})


def check_syntax(body: Drafts) -> Syntax:
    """What the parsers say about these very drafts.

    Quick, and apart from the analysis: a screen has to know it for the text that it
    shows, also when that is analysed later or not at all.
    """
    g = editable(body.repo)
    try:
        found = check(g, accepted(g, body.files))
    except Refused as exc:
        raise refusal(exc) from exc
    return found.model_copy(update={"revision": body.revision})


def starting(repo: str, path: str) -> Baseline:
    """Whether the calls into a file fit what it takes, before any edit."""
    try:
        return baseline(editable(repo), path)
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
    g = editable(body.repo)
    try:
        texts = accepted(g, body.files)
    except Refused as exc:
        raise refusal(exc) from exc
    if not texts:
        raise HTTPException(400, "There are no edits yet")
    return g, texts, unified(g.sources, texts)


class Keeping(Drafts):
    # What to do when somebody saved a newer version meanwhile. Empty: refuse, and say
    # so. merge: put the edits on top of it. apart: save without its edits.
    how: Literal["", "merge", "apart"] = ""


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


def save(body: Keeping) -> Saved:
    """Keep the edits as a new version of the project. The original stays as it is."""
    if workspace.get():
        from .hosted.projects import signed_in

        signed_in()
    g, texts, text = changes(body)
    for path, new in texts.items():
        wrong = mistake(path, new, g.sources[path])
        # A file that was broken already may stay so, to be repaired in steps.
        if wrong and not mistake(path, g.sources[path], g.sources[path]):
            raise HTTPException(400, f"Not saved: {path}, line {wrong[0]}: {wrong[1]}")
    if workspace.get():
        new = save_hosted(g, texts, text, body.how)
        return Saved(id=new.id, name=new.name)
    try:
        new, name = save_local(g, texts, text)
    except (OSError, ValueError) as exc:
        raise HTTPException(400, f"Not saved: {exc}") from exc
    return Saved(id=new.id, name=name)


def save_hosted(g, texts, text, how):
    from .hosted import projects

    if how == "merge" and g.id not in SAMPLES:
        newest = project(projects.newest(g.id)["id"])
        clash = between(g, newest, texts)
        if clash:
            raise conflict(projects.newest(g.id), clash)
        g, text = newest, unified(newest.sources, texts)
    fresh = index(None, given=g.model_copy(update={"sources": {**g.sources, **texts}}))
    try:
        return projects.save(g, fresh, text, counted(text), how == "apart")
    except projects.Newer as exc:
        clash = between(g, project(exc.newest["id"]), texts)
        raise conflict(exc.newest, clash) from exc


def between(g, newest, texts):
    """The edited files that somebody else changed as well."""
    return [p for p in sorted(texts) if newest.sources.get(p) != g.sources[p]]


def conflict(newest, clash):
    """Refuses a save, and tells the screen what the reader can choose from."""
    by = newest["login"] or "Somebody"
    return HTTPException(
        409,
        {
            "message": f"{by} saved {newest['name']} after you began to edit. "
            + (
                f"It also changes {', '.join(clash)}."
                if clash
                else "It changes other files than you did."
            ),
            "newest": newest["id"],
            "name": newest["name"],
            "files": clash,
        },
    )


def history(repo: str) -> list[Version]:
    """A project and its saved versions, whichever of them is asked about."""
    project(repo)
    return versions(repo)


def fingerprints(repo: str) -> dict[str, str]:
    """The SHA-256 of every file as it was read, by path. Never the text itself.

    Someone with the files on their own computer finds out with it which of them have
    changed since.
    """
    return {
        path: hashlib.sha256(text.encode(errors="replace")).hexdigest()
        for path, text in project(repo).sources.items()
    }


class Assistant(BaseModel):
    model: str  # empty when none is set up


def assistant() -> Assistant:
    """Which language model an explanation would be asked from."""
    return Assistant(model=wording.destination())


class Wording(Drafts):
    # Whether the reader agreed to send lines of this code to the model.
    consent: bool = False
    # The model that they were told it goes to, as /drafts/assistant names it.
    to: str = ""


def agreed(body):
    """Whether code may be sent. Agreeing to one model does not cover another.

    Which one answers can change under an open page: somebody signs out elsewhere, or
    their sign-in ends, and the site's own model takes over from their Copilot.
    """
    now = wording.destination()
    if body.consent and body.to != now:
        why = f"Nothing was sent. {now or 'No AI model'} would answer now, and that is "
        raise HTTPException(409, why + "not what you agreed to")
    return body.consent


def explain(body: Wording) -> Explanation:
    """The analysis in sentences, from a language model only with consent."""
    return wording.explanation(examined(editable(body.repo), body), agreed(body))


def ask_model(body: Wording) -> Detection:
    """What a language model says the edits change, from their code alone.

    Rules never answer in its place. Whether the reader may see the project is checked
    first, and whether they agreed before any of its code is looked up. Files that a
    parser cannot read are not asked about, whatever the screen believed.
    """
    g = editable(body.repo)
    if not wording.model():
        note = "No AI model is set up here, so nothing was sent."
        return Detection(status="unavailable", revision=body.revision, note=note)
    if not agreed(body):
        raise HTTPException(403, "Nothing was sent, because you did not agree to it")
    try:
        texts = accepted(g, body.files)
    except Refused as exc:
        raise refusal(exc) from exc
    if not texts:
        raise HTTPException(400, "There are no edits to ask about")
    found = detect(g, texts)
    syntax = found.syntax.model_copy(update={"revision": body.revision})
    beside = {"revision": body.revision, "syntax": syntax}
    # The model has answered by now. An answer is worth showing without the comparison.
    try:
        beside["versus"] = compare(g, analyse(g, body.files, rules(g)), found, texts)
    except Exception:
        log.exception("The model's answer could not be compared with the rules")
    return found.model_copy(update=beside)


class Mend(Wording):
    # What the reader wants put right besides what the checks find, in words.
    about: list[str] = Field(default_factory=list, max_length=8)


def correct(body: Mend) -> Mending:
    """Corrected code for the edits, from a language model, as far as it holds up."""
    g = editable(body.repo)
    if not wording.model():
        note = "No AI model is set up here, so nothing was sent."
        return Mending(status="unavailable", revision=body.revision, note=note)
    if not agreed(body):
        raise HTTPException(403, "Nothing was sent, because you did not agree to it")
    try:
        texts = accepted(g, body.files)
    except Refused as exc:
        raise refusal(exc) from exc
    if not texts:
        raise HTTPException(400, "There are no edits to correct")
    found = mend(g, texts, body.about)
    syntax = found.syntax.model_copy(update={"revision": body.revision})
    return found.model_copy(update={"revision": body.revision, "syntax": syntax})


class Prove(Wording):
    # What the test should try, as the model predicted it for this draft.
    predicted: Predicted


def new_test(body: Prove) -> NewTest:
    """A test for the edits, from a language model, if it holds up. It is never run."""
    g = editable(body.repo)
    if not wording.model():
        note = "No AI model is set up here, so nothing was sent."
        return NewTest(status="unavailable", revision=body.revision, note=note)
    if not agreed(body):
        raise HTTPException(403, "Nothing was sent, because you did not agree to it")
    try:
        texts = accepted(g, body.files)
    except Refused as exc:
        raise refusal(exc) from exc
    if not texts:
        raise HTTPException(400, "There are no edits to test")
    found = write_test(g, texts, body.predicted)
    return found.model_copy(update={"revision": body.revision})


class SampleProject(BaseModel):
    id: str
    name: str
    title: str
    language: str
    about: str
    # The project it is open as, or nothing when it has to be added first.
    repo: str = ""


def shop_home():
    return folder("sample-shop").parent


def outgrown():
    """Whether the copy of the shop is from an earlier CodeAtlas, whose shop had other
    files. Edits that somebody made to the copy do not count."""
    home = shop_home()
    if not (home / "sample-shop").exists():
        return False
    try:
        return (home / "version").read_text() != shop_version()
    except OSError:
        return True


def samples() -> list[SampleProject]:
    """The projects that come with CodeAtlas."""
    here = {r["name"]: r["id"] for r in repos()}
    if not workspace.get() and outgrown():
        here.pop("sample-shop", None)  # adding it again brings the new one
    return [
        SampleProject(
            id=s.id,
            name=s.name,
            title=s.title,
            language=s.language,
            about=s.about,
            repo=s.id if workspace.get() else here.get(s.name, ""),
        )
        for s in SAMPLES.values()
    ]


def sample(name: str = "sample-shop") -> Job:
    """Add a project that comes with CodeAtlas, to look around in or try edits on."""
    if name not in SAMPLES:
        raise HTTPException(404, "There is no such sample")
    chosen = SAMPLES[name]
    # Not the original, so that nothing changes a part of CodeAtlas itself.
    target = folder(name)
    home = target.parent
    if name == "sample-shop" and outgrown():
        # Kept beside it, in case somebody worked in it.
        number = 1
        while (home / f"earlier-{number}").exists():
            number += 1
        target.rename(home / f"earlier-{number}")
    if not target.exists():
        home.mkdir(exist_ok=True)
        # Under its own name only once it is whole, in case this is broken off.
        with tempfile.TemporaryDirectory(dir=home) as half:
            whole = Path(half) / chosen.name
            whole.mkdir()
            unpack(chosen, whole)
            whole.rename(target)
        if name == "sample-shop":
            (home / "version").write_text(shop_version())
    return submit(ImportRequest(path=str(target)))


OFFERED = [
    ("/drafts/check", check_syntax, "POST"),
    ("/drafts/analyze", analyze, "POST"),
    ("/drafts/baseline", starting, "GET"),
    ("/drafts/patch", patch, "POST"),
    ("/drafts/save", save, "POST"),
    ("/drafts/explain", explain, "POST"),
    ("/drafts/detect", ask_model, "POST"),
    ("/drafts/mend", correct, "POST"),
    ("/drafts/test", new_test, "POST"),
    ("/drafts/assistant", assistant, "GET"),
    ("/repos/{repo}/versions", history, "GET"),
    ("/repos/{repo}/fingerprints", fingerprints, "GET"),
    ("/repos/{repo}/patch", saved_patch, "GET"),
    ("/samples", samples, "GET"),
]

router = APIRouter(route_class=WorkspaceRoute)
for address, answer, method in OFFERED:
    router.add_api_route(address, answer, methods=[method])
router.add_api_route("/repos/sample", sample, methods=["POST"])

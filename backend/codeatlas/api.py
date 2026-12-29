import re
import time
from pathlib import Path

import networkx as nx
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel

from .accuracy import (
    UNMEASURED,
    Choosing,
    Deletions,
    Measured,
    Planted,
    Repairs,
    Study,
    Track,
    choosing,
    deletions,
    measured,
    planted,
    repairs,
    study,
    track,
)
from .analysis import remote
from .analysis.history import Commit, commits, drift, snapshot
from .analysis.intel import (
    Change,
    Impact,
    Route,
    diff_nodes,
    directions,
    file_diffs,
    impact,
    link_breakdown,
    network,
    read_diff,
    some,
)
from .analysis.modernize import Plan, plan
from .analysis.report import Design, Report, build
from .analysis.risk import Chance, chances
from .assistant.copilot import Answer, Question, ask
from .indexing import past
from .indexing.aside import LARGEST, decoded, noted, plain
from .indexing.coverage import gap
from .indexing.engine import index, safe_parse
from .indexing.ingest import router as ingest_router
from .indexing.store import load, repos, root_for, workspace
from .live.room import router as room_router
from .live.traffic import Traffic, compare
from .live.watch import router as live_router
from .local_account import router as account_router
from .models import Graph, Node
from .views.architecture import Architecture, architecture, tiers
from .views.atlas import Atlas, aggregate
from .views.exports import Export, render
from .views.flow import Diagram, Message, cfg, explore, sequence
from .views.gist import Gist
from .views.gist import project as gist_of
from .views.tour import TourStop, tour
from .workbench import router as workbench_router
from .workspace_access import WorkspaceRoute

app = FastAPI(title="CodeAtlas")
app.include_router(ingest_router)
app.include_router(live_router)
app.include_router(room_router)
app.include_router(workbench_router)
app.include_router(account_router)


class Health(BaseModel):
    status: str


@app.get("/health")
def health() -> Health:
    return Health(status="ready")


class Repo(BaseModel):
    id: str
    name: str
    # The project that this is a saved version of, or nothing.
    version_of: str = ""
    # What this person may do with it: owner, editor or viewer.
    role: str = "owner"
    # Comes with CodeAtlas, for everyone to look around in.
    sample: bool = False
    # Whose project it is, when somebody else shared it.
    shared_by: str = ""
    people: int = 1


@app.get("/repos")
def repositories() -> list[Repo]:
    return [Repo(**r) for r in repos()]


def graph_for(repo: str) -> Graph:
    try:
        return load(repo)
    except KeyError as exc:
        raise HTTPException(404, "Repository not indexed") from exc


@app.get("/repos/{repo}/atlas")
def atlas(repo: str, level: int = Query(0, ge=0, le=3)) -> Atlas:
    from .indexing.engine import db

    if workspace.get():
        return aggregate(graph_for(repo), level)
    with db() as conn:
        if conn.execute(
            "select 1 from sqlite_master where type='table' and name='bundles'"
        ).fetchone():
            row = conn.execute(
                "select data from bundles where repo=? and level=?", (repo, level)
            ).fetchone()
            if row:
                return Atlas.model_validate_json(row[0])
    return aggregate(graph_for(repo), level)


@app.get("/repos/{repo}/architecture")
def layered(
    repo: str,
    level: str = "components",
    focus: str = "",
    tests: bool = False,
    full: bool = False,
) -> Architecture:
    return architecture(graph_for(repo), level, focus, tests, full)


@app.get("/repos/{repo}/graph")
def graph(repo: str) -> Atlas:
    g = graph_for(repo)
    return Atlas(nodes=list(g.nodes.values()), edges=g.edges, tiers=tiers(g))


@app.get("/repos/{repo}/dependency-cycles")
def dependency_cycles(repo: str) -> list[list[str]]:
    net = network(graph_for(repo))
    return sorted(
        sorted(group)
        for group in nx.strongly_connected_components(net)
        if len(group) > 1 or any(net.has_edge(node, node) for node in group)
    )


@app.get("/search")
def search(repo: str, q: str = "") -> list[Node]:
    term = q.strip().lower()
    word = re.compile(r"(?<![a-z0-9])" + re.escape(term))
    found = []
    for n in graph_for(repo).nodes.values():
        name = n.name.lower()
        if term in name:
            # Best first: the whole name, its start, the start of a word in it.
            rank = (
                0
                if name == term
                else 1
                if name.startswith(term)
                else 2
                if word.search(name)
                else 3
            )
        elif term in (n.qualname + " " + n.path).lower():
            rank = 4
        else:
            continue
        # Among equals, code before its tests and short names before long.
        found.append((rank, n.layer == "test", len(name), name, n.id))
    nodes = graph_for(repo).nodes
    return [nodes[key[-1]] for key in sorted(found)[:100]]


@app.get("/nodes/{key:path}/neighbors")
def neighbors(
    repo: str,
    key: str,
    dir: str = "both",
    depth: int = Query(1, ge=1, le=4),
    kinds: str = "",
) -> Atlas:
    g = graph_for(repo)
    if key not in g.nodes:
        raise HTTPException(404, "Unknown symbol")
    allowed = set(kinds.split(",")) if kinds else None
    edges = [
        e
        for e in g.edges
        if e.kind != "CONTAINS" and (not allowed or e.kind in allowed)
    ]
    seen = {key}
    frontier = {key}
    selected = {}
    for _ in range(depth):
        nxt = set()
        for e in edges:
            if (dir != "up" and e.src in frontier) or (
                dir != "down" and e.dst in frontier
            ):
                selected[e.id] = e
                nxt.update((e.src, e.dst))
        frontier = nxt - seen
        seen.update(nxt)
    return Atlas(
        nodes=[g.nodes[i] for i in sorted(seen)], edges=list(selected.values())
    )


@app.get("/nodes/{node_id:path}")
def detail(repo: str, node_id: str) -> Node:
    node = graph_for(repo).nodes.get(node_id)
    if not node:
        raise HTTPException(404, "Unknown symbol")
    return node


class Source(BaseModel):
    path: str
    start: int
    text: str


def source(
    repo: str, path: str, start: int = Query(1, ge=1), end: int | None = None
) -> Source:
    g = graph_for(repo)
    if path not in g.sources:
        raise HTTPException(404, "Source is unavailable for this symbol")
    if start == 1 and end is None:
        return Source(path=path, start=1, text=g.sources[path])
    return Source(
        path=path,
        start=start,
        text="\n".join(g.sources[path].splitlines()[start - 1 : end]),
    )


app.router.add_api_route(
    "/source", source, methods=["GET"], route_class_override=WorkspaceRoute
)


@app.get("/locate")
def locate(repo: str, path: str, line: int = Query(ge=1)) -> Node | None:
    spans = [
        n
        for n in graph_for(repo).nodes.values()
        if n.path == path and n.start_line <= line <= n.end_line
    ]
    return min(
        spans,
        key=lambda n: (
            n.end_line - n.start_line,
            n.kind in {"module", "file"},
            -len(n.qualname),
        ),
        default=None,
    )


@app.get("/flow/exec/{key:path}")
def execution(
    repo: str, key: str, depth: int = Query(4, ge=1, le=8), hide_noise: bool = False
) -> list[Message]:
    g = graph_for(repo)
    if key not in g.nodes:
        raise HTTPException(404, "Unknown entry point")
    return sequence(g, key, depth, hide_noise)


@app.get("/flow/{mode}/{key:path}")
def diagram(
    repo: str,
    mode: str,
    key: str,
    depth: int = Query(2, ge=1, le=8),
    direction: str = "both",
    hide_noise: bool = False,
) -> Diagram:
    g = graph_for(repo)
    if key not in g.nodes:
        raise HTTPException(404, "Unknown symbol")
    return (
        cfg(g, key)
        if mode == "cfg"
        else explore(g, key, mode, depth, direction, hide_noise)
    )


@app.get("/paths")
def routes(
    repo: str,
    start: str = Query(alias="from"),
    end: str = Query(alias="to"),
    k: int = Query(3, ge=1, le=3),
) -> list[Route]:
    return directions(graph_for(repo), start, end, k)


def upstream(g: Graph) -> str:
    """Where the versions of a project without Git history are found: the GitHub project
    behind a hosted copy, or the record that comes with a sample."""
    if known := past.origin(g):
        return known
    if not workspace.get():
        return ""
    if not g.origin:
        raise HTTPException(
            400,
            "This copy has no Git history. Add the project with its GitHub link to "
            "compare its versions.",
        )
    return g.origin


@app.post("/impact")
def closure(body: Change) -> Impact:
    g = graph_for(body.repo)
    diff = body.diff
    if body.base:
        from .analysis.intel import revision_diff

        try:
            diff = revision_diff(root_for(body.repo), body.base, body.head or "HEAD")
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    return impact(g, set(body.ids) | diff_nodes(g, diff))


@app.post("/report")
def change_report(body: Change) -> Report:
    """What a change breaks, its business rules and missing tests, and a verdict."""
    from .analysis.contract import data
    from .analysis.guardian import at_revision, rules_of, structure

    g = graph_for(body.repo)
    before = None
    if body.base:
        from .analysis.guardian import compare as revisions
        from .analysis.intel import SAME, WORKING, revision_diff

        if origin := upstream(g):
            try:
                return remote.compare(origin, body.base, body.head or "HEAD")[0]
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
        root = root_for(body.repo)
        try:
            if body.head != WORKING:
                if not revision_diff(root, body.base, body.head or "HEAD"):
                    raise ValueError(SAME)
                return revisions(root, body.base, body.head or "HEAD")[0]
            body.diff = revision_diff(root, body.base, WORKING)
            if body.diff.strip():
                before = at_revision(root, body.base)
                rules = rules_of(root)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if not body.diff.strip():
            raise HTTPException(400, "There are no changes since that version.")
    if not body.diff.strip():
        known = [i for i in body.ids if i in g.nodes]
        if not known:
            raise HTTPException(400, "Choose the code you want to change")
        return build(g, known)
    if not file_diffs(body.diff):
        raise HTTPException(
            400,
            "This does not look like a diff. Paste the output of git diff, including "
            "the lines that start with +++ and @@.",
        )
    reading = read_diff(g, body.diff)
    ids = reading.ids | (set(body.ids) & g.nodes.keys())
    if not ids and not reading.quiet and not reading.moved:
        raise HTTPException(
            400,
            f"None of the files in this diff are in {g.name}: "
            f"{some(reading.unknown, 4)}. If they are new, read the project again first.",
        )
    design = (
        structure(before, g, rules, body.diff)[0]
        if before
        # A diff alone does not show the old code, but its migrations speak for themselves.
        else Design(data=data(g, body.diff))
    )
    return build(g, ids, reading=reading, design=design)


@app.post("/ai/ask", response_model=Answer)
def answer(body: Question, stream: bool = False):
    result = ask(graph_for(body.repo), body)
    if stream:
        import json

        def events():
            for line in result.answer_md.splitlines():
                yield "event: token\ndata: " + json.dumps(line + "\n") + "\n\n"
            yield "event: result\ndata: " + result.model_dump_json() + "\n\n"

        return StreamingResponse(events(), media_type="text/event-stream")
    return result


@app.get("/ai/explain/{key:path}")
def explain(repo: str, key: str) -> Answer:
    return ask(
        graph_for(repo),
        Question(repo=repo, selection=key, question="Explain selection"),
    )


@app.get("/ai/cached-explanation/{key:path}")
def cached_explanation(repo: str, key: str) -> Answer | None:
    return ask(
        graph_for(repo),
        Question(repo=repo, selection=key, question="Explain selection"),
        cache_only=True,
    )


class Contract(BaseModel):
    json_schema: dict
    openapi: dict
    dataclass: str


@app.get("/contracts/copybook/{key:path}")
def copybook(repo: str, key: str) -> Contract:
    import keyword
    import re

    from .adapters.cobol import contract

    g = graph_for(repo)
    n = g.nodes.get(key)
    if not n or n.kind != "copybook":
        raise HTTPException(404, "Select a copybook")
    schema = contract(g.sources[n.path])

    def identifier(text):
        name = re.sub(r"\W", "_", text)
        return "_" + name if name[:1].isdigit() or keyword.iskeyword(name) else name

    types = {"string": "str", "integer": "int", "number": "Decimal", "array": "list"}
    fields = [
        f"    {identifier(k.lower())}: {types.get(v.get('type'), 'object')}"
        for k, v in schema["properties"].items()
    ]
    code = (
        "from dataclasses import dataclass\nfrom decimal import Decimal\n\n@dataclass\nclass "
        + identifier(n.name)
        + ":\n"
        + "\n".join(fields or ["    pass"])
    )
    return Contract(
        json_schema=schema,
        openapi={"components": {"schemas": {n.name: schema}}},
        dataclass=code,
    )


class Frame(BaseModel):
    commit: Commit
    files: list[str]
    drift: dict[str, float]
    # For a sample: what its versions are, and where the project itself is.
    about: str = ""
    link: str = ""


@app.get("/git/snapshots")
def timeline(repo: str) -> list[Commit]:
    if origin := upstream(graph_for(repo)):
        # Each of these is downloaded and read in turn, so fewer than from Git.
        return listed(origin)[-10:]
    return commits(root_for(repo))


def listed(origin):
    try:
        return remote.recent(origin, int(time.time() // 300))
    except (ValueError, SyntaxError) as exc:
        raise HTTPException(400, "GitHub did not list this project's commits") from exc


@app.get("/git/snapshot/{sha}")
def frame(repo: str, sha: str) -> Frame:
    origin = upstream(graph_for(repo))
    root = "" if origin else root_for(repo)
    c = next((c for c in timeline(repo) if c.sha == sha), None)
    if not c:
        raise HTTPException(404, "Unknown snapshot")
    try:
        g = remote.version(origin, sha).graph if origin else snapshot(root, repo, sha)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    key = remote.sample(origin)
    about, link = past.about(key) if key else ("", "")
    return Frame(
        commit=c, files=sorted(g.sources), drift=drift(g), about=about, link=link
    )


@app.get("/lenses/{name}")
def lens(repo: str, name: str) -> dict[str, float | str]:
    g = graph_for(repo)
    special = {
        "ghost towns": "is_dead",
        "language": "lang",
        "domain": "domain_id",
    }
    if name == "change coupling":
        counts = {}
        for e in g.edges:
            if e.kind == "CO_CHANGES":
                for i in [e.src, e.dst]:
                    counts[i] = counts.get(i, 0) + e.weight
        return counts
    if name == "layer":
        layers = tiers(g)
        return {
            i: n.layer if n.layer == "test" else layers.get(n.path, n.layer)
            for i, n in g.nodes.items()
        }
    if name in special:
        return {i: getattr(n, special[name]) for i, n in g.nodes.items()}
    if name not in {
        "complexity",
        "churn_90d",
        "hotspot_score",
        "top_author_share",
        "test_refs",
    }:
        raise HTTPException(404, "Unknown lens")
    return {i: getattr(n.metrics, name) for i, n in g.nodes.items()}


class Candidate(BaseModel):
    repo: str
    domain: str


@app.post("/modernize/plan")
def modernize(body: Candidate) -> Plan:
    g = graph_for(body.repo)
    if body.domain not in g.nodes:
        raise HTTPException(404, "Unknown candidate")
    return plan(g, body.domain)


@app.get("/repos/{repo}/gist")
def about_project(repo: str) -> Gist:
    """What a project is about: its purpose, what it does and the ideas behind it."""
    return gist_of(graph_for(repo))


@app.get("/tours")
def onboarding(repo: str) -> list[TourStop]:
    """A few places worth seeing first, in the order a newcomer needs them."""
    return tour(graph_for(repo))


@app.post("/export")
def export_file(body: Export) -> Response:
    try:
        content, mime = render(graph_for(body.repo), body)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return Response(content, media_type=mime)


class Edit(BaseModel):
    repo: str
    path: str
    original: str
    text: str


def save(body: Edit) -> Repo:
    import os
    from tempfile import NamedTemporaryFile

    from filelock import FileLock

    g = graph_for(body.repo)
    if body.path not in g.sources:
        raise HTTPException(404, "Unknown source")
    root = root_for(body.repo).resolve()
    path = root / body.path
    if path.is_symlink() or not path.resolve().is_relative_to(root):
        raise HTTPException(400, "Unsupported source path")
    lock = Path(os.getenv("CODEATLAS_DATA", ".codeatlas")) / (g.id + ".lock")
    with FileLock(str(lock)):
        try:
            raw = path.read_bytes()
            current, encoding, mark = decoded(raw)
        except FileNotFoundError as exc:
            raise HTTPException(409, "File was deleted or moved on disk.") from exc
        if current != body.original:
            raise HTTPException(409, "File changed on disk. Reload before editing.")
        if len(body.text.encode()) > LARGEST:
            raise HTTPException(413, "Edited file exceeds the indexing limit")
        _, problem = safe_parse((body.path, body.text))
        if problem and not safe_parse((body.path, body.original))[1]:
            # Indexed like this, the file would vanish from every view. One that
            # was already broken may be saved, so it can be repaired in steps.
            raise HTTPException(400, "Not saved: " + problem)
        text = body.text
        if "\r\n".encode(encoding) in raw:
            text = plain(text).replace("\n", "\r\n")
        try:
            # Other tools read this file too, so it keeps the encoding that it has.
            written = mark + text.encode(encoding)
        except UnicodeEncodeError as exc:
            raise HTTPException(
                400,
                f"Not saved: this file is stored as {encoding}, which has no "
                f"{exc.object[exc.start]}.",
            ) from exc
        with NamedTemporaryFile(mode="wb", dir=path.parent, delete=False) as f:
            f.write(written)
        os.chmod(f.name, path.stat().st_mode)
        os.replace(f.name, path)
        index(root)
    return Repo(id=g.id, name=g.name)


app.router.add_api_route(
    "/source", save, methods=["PUT"], route_class_override=WorkspaceRoute
)


class Stats(BaseModel):
    files: int
    nodes: int
    edges: int
    unresolved_ratio: float
    links: dict[str, int]
    timings: dict[str, float]
    languages: list[str]
    errors: list[str]
    # What the project has that CodeAtlas does not read, or nothing.
    gap: str


@app.get("/repos/{repo}/stats")
def stats(repo: str) -> Stats:
    g = graph_for(repo)
    links = [e for e in g.edges if e.kind != "CONTAINS"]
    return Stats(
        files=len(g.sources),
        nodes=len(g.nodes),
        edges=len(g.edges),
        unresolved_ratio=sum(e.resolution == "unresolved" for e in links)
        / max(1, len(links)),
        links=link_breakdown(g),
        timings=g.timings,
        languages=sorted({n.lang for n in g.nodes.values()}),
        errors=g.errors,
        gap=" ".join(filter(None, [gap(g.skipped, len(g.sources)), noted(g.aside)])),
    )


class Scores(BaseModel):
    precision: float
    recall: float
    f1: float


class Evaluation(Scores):
    labelled: int
    per_kind: dict[str, Scores]


class Trust(BaseModel):
    measured: list[Measured]
    unmeasured: list[str]
    choosing: Choosing | None
    risk: Study | None = None
    planted: Planted | None = None  # how far mistakes spread, by who relies on the code
    chances: list[Chance] = []  # how often edits changed a result, by who said what
    edits: Track | None = None  # the AI and the rules, about edits that were run
    deletions: Deletions | None = None  # the rules, about code taken out of projects
    repairs: Repairs | None = None  # how often the AI corrected a broken draft
    checks: dict[str, Evaluation]


@app.get("/eval/trust")
def trust() -> Trust:
    """Scores against other people's answers, and this project's own small checks."""
    from .cli import evaluate

    base = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
    return Trust(
        measured=measured(),
        unmeasured=list(UNMEASURED),
        choosing=choosing(),
        risk=study(),
        planted=planted(),
        chances=chances(),
        edits=track(),
        deletions=deletions(),
        repairs=repairs(),
        checks={
            lang: Evaluation(**evaluate(base / lang))
            for lang in (
                "py_golden",
                "java_golden",
                "ts_golden",
                "sol_golden",
                "cobol_golden",
                "fortran_golden",
            )
            if (base / lang).is_dir()
        },
    )


@app.get("/repos/{repo}/traffic")
def traffic(repo: str) -> Traffic:
    return compare(graph_for(repo))


@app.get("/git/compare/refs")
def comparison_refs(repo: str):
    from .analysis.history import git

    if origin := upstream(graph_for(repo)):
        found = listed(origin)
        try:
            return {"branches": remote.branches(origin)[:200], "commits": found}
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    root = root_for(repo)
    branches = git(
        root, "for-each-ref", "--format=%(refname:short)", "refs/heads", "refs/remotes"
    )
    return {
        "branches": branches.stdout.decode(errors="replace").splitlines(),
        "commits": commits(root),
    }


@app.get("/git/compare")
def compare_revisions(repo: str, base: str, head: str):
    from .analysis.history import compare_graphs
    from .analysis.intel import resolve_commit

    if origin := upstream(graph_for(repo)):
        try:
            left, right = (remote.resolve(origin, ref) for ref in (base, head))
            before, after = (remote.version(origin, i).graph for i in (left, right))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"base": left, "head": right, **compare_graphs(before, after)}
    root = root_for(repo)
    try:
        left, right = (resolve_commit(root, ref) for ref in (base, head))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    before = snapshot(root, repo, left)
    after = before if left == right else snapshot(root, repo, right)
    return {"base": left, "head": right, **compare_graphs(before, after)}

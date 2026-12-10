from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel

from .atlas import Atlas, aggregate
from .copilot import Answer, Question, ask
from .engine import index
from .exports import Export, render, tour
from .flow import Diagram, cfg, explore
from .history import Commit, commits, drift, snapshot
from .intel import Change, Impact, Route, diff_nodes, directions, impact
from .models import Graph, Node
from .modernize import Plan, plan
from .store import load, repos, root_for

app = FastAPI(title="CodeAtlas")


class Health(BaseModel):
    status: str


@app.get("/health")
def health() -> Health:
    return Health(status="ready")


class Repo(BaseModel):
    id: str
    name: str


class LocalRepo(BaseModel):
    path: str


@app.get("/repos")
def repositories() -> list[Repo]:
    return [Repo(**r) for r in repos()]


@app.post("/repos")
def ingest(body: LocalRepo) -> Repo:
    try:
        graph = index(Path(body.path))
    except (OSError, ValueError) as exc:
        raise HTTPException(400, str(exc)) from exc
    return Repo(id=graph.id, name=graph.name)


def graph_for(repo: str) -> Graph:
    try:
        return load(repo)
    except KeyError as exc:
        raise HTTPException(404, "Repository not indexed") from exc


@app.get("/repos/{repo}/atlas")
def atlas(repo: str, level: int = Query(0, ge=0, le=3)) -> Atlas:
    return aggregate(graph_for(repo), level)


@app.get("/repos/{repo}/graph")
def graph(repo: str) -> Atlas:
    g = graph_for(repo)
    return Atlas(nodes=list(g.nodes.values()), edges=g.edges)


@app.get("/search")
def search(repo: str, q: str = "") -> list[Node]:
    return [
        n
        for n in graph_for(repo).nodes.values()
        if q.lower() in (n.qualname + " " + n.path).lower()
    ][:100]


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


@app.get("/source")
def source(
    repo: str, path: str, start: int = Query(1, ge=1), end: int | None = None
) -> Source:
    g = graph_for(repo)
    if path not in g.sources:
        raise HTTPException(404, "Source is unavailable for this symbol")
    return Source(
        path=path,
        start=start,
        text="\n".join(g.sources[path].splitlines()[start - 1 : end]),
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


@app.post("/impact")
def closure(body: Change) -> Impact:
    g = graph_for(body.repo)
    return impact(g, set(body.ids) | diff_nodes(g, body.diff))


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


class Contract(BaseModel):
    schema_json: dict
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
        schema_json=schema,
        openapi={"components": {"schemas": {n.name: schema}}},
        dataclass=code,
    )


class Frame(BaseModel):
    commit: Commit
    files: list[str]
    drift: dict[str, float]


@app.get("/git/snapshots")
def timeline(repo: str) -> list[Commit]:
    graph_for(repo)
    return commits(root_for(repo))


@app.get("/git/snapshot/{sha}")
def frame(repo: str, sha: str) -> Frame:
    graph_for(repo)
    root = root_for(repo)
    c = next((c for c in commits(root) if c.sha == sha), None)
    if not c:
        raise HTTPException(404, "Unknown snapshot")
    g = snapshot(root, repo, sha)
    return Frame(commit=c, files=sorted(g.sources), drift=drift(g))


@app.get("/lenses/{name}")
def lens(repo: str, name: str) -> dict[str, float | str]:
    g = graph_for(repo)
    special = {
        "ghost towns": "is_dead",
        "layer": "layer",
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


@app.get("/tours")
def onboarding(repo: str) -> list[dict[str, str]]:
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


@app.put("/source")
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
        if (
            path.read_text(encoding="utf-8-sig").splitlines()
            != body.original.splitlines()
        ):
            raise HTTPException(409, "File changed on disk. Reload before editing.")
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as f:
            f.write(body.text)
        os.chmod(f.name, path.stat().st_mode)
        os.replace(f.name, path)
        index(root)
    return Repo(id=g.id, name=g.name)

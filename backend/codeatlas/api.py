from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel

from .atlas import Atlas, aggregate
from .engine import index
from .models import Graph, Node
from .store import load, repos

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

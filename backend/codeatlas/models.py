from typing import Literal

from pydantic import BaseModel, Field


class Metrics(BaseModel):
    sloc: int = 0
    complexity: int = 0
    fan_in: int = 0
    fan_out: int = 0
    test_refs: int = 0
    churn_90d: int = 0
    commits: int = 0
    authors: int = 0
    top_author_share: float = 0
    hotspot_score: float = 0


class Node(BaseModel):
    id: str
    kind: str
    name: str
    qualname: str
    lang: str
    path: str = ""
    start_line: int = 1
    end_line: int = 1
    parent_id: str = ""
    domain_id: str = ""
    layer: str = "domain"
    is_entry_point: bool = False
    is_dead: bool = False
    is_external: bool = False
    metrics: Metrics = Field(default_factory=Metrics)


class Evidence(BaseModel):
    path: str
    line: int
    snippet: str


class Edge(BaseModel):
    id: str
    src: str
    dst: str
    kind: str
    confidence: float
    resolution: Literal["exact", "import", "heuristic", "unresolved", "runtime", "git"]
    evidence: list[Evidence]
    weight: int = 1


class Aside(BaseModel):
    """A file that is not in the map, and the names in it with their first line."""

    why: str  # large, folder or language
    names: dict[str, int] = Field(default_factory=dict)


class Graph(BaseModel):
    id: str
    name: str
    nodes: dict[str, Node] = Field(default_factory=dict)
    edges: list[Edge] = Field(default_factory=list)
    sources: dict[str, str] = Field(default_factory=dict)
    errors: list[str] = Field(default_factory=list)
    timings: dict[str, float] = Field(default_factory=dict)
    # Which version of the indexer read the code.
    version: str = ""
    # Source files in languages that are not read, counted by language.
    skipped: dict[str, int] = Field(default_factory=dict)
    # Source files that are not in the map, searched for names only.
    aside: dict[str, Aside] = Field(default_factory=dict)
    # Files such as tsconfig.json that say how imports are written.
    settings: dict[str, str] = Field(default_factory=dict)
    # What the project says about itself, and the file that says it.
    readme: str = ""
    readme_path: str = ""
    # Where a stored copy came from, such as github.com/owner/name.
    origin: str = ""
    # For a version saved from a draft: the project it was made from, and the change.
    version_of: str = ""
    patch: str = ""


def symbol(kind, lang, path, qual, **fields):
    return Node(
        id=f"{kind}:{lang}:{path}#{qual}",
        kind=kind,
        lang=lang,
        path=path,
        qualname=qual,
        name=qual.split("/")[-1]
        if kind == "file"
        else qual
        if kind
        in {
            "external_api",
            "endpoint",
            "table",
            "datafile",
            "domain",
            "copybook",
            "package",
        }
        else qual.rsplit(".", 1)[-1],
        **fields,
    )

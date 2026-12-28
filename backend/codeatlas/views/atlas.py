from collections import defaultdict

from pydantic import BaseModel

from ..models import Edge, Graph, Node


class Atlas(BaseModel):
    nodes: list[Node]
    edges: list[Edge]
    # The layer of each file, as the architecture diagram has it.
    tiers: dict[str, str] = {}


def aggregate(g: Graph, level: int) -> Atlas:
    kinds = (
        {"domain"},
        {"package"},
        {"file"},
        {
            "function",
            "method",
            "class",
            "module",
            "paragraph",
            "program",
            "jcl_step",
            "copybook",
            "section",
            "field",
            "external_api",
        },
    )[level]
    visible = {
        i
        for i, n in g.nodes.items()
        if n.kind in kinds or n.is_entry_point or n.kind in {"datafile", "table"}
    }
    owners = {}
    for i, n in g.nodes.items():
        while n.id not in visible and n.parent_id:
            n = g.nodes[n.parent_id]
        owners[i] = n.id if n.id in visible else None
    bundles = defaultdict(list)
    for e in g.edges:
        a, b = owners[e.src], owners[e.dst]
        if a and b and a != b and e.kind != "CONTAINS":
            bundles[a, b, e.kind].append(e)
    edges = []
    for (a, b, k), group in bundles.items():
        e = group[0].model_copy(
            update={
                "src": a,
                "dst": b,
                "weight": sum(x.weight for x in group),
                "confidence": min(x.confidence for x in group),
                "evidence": [v for x in group for v in x.evidence],
            }
        )
        edges.append(e)
    return Atlas(nodes=[g.nodes[i] for i in sorted(visible)], edges=edges)

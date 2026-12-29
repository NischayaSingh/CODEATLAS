from collections import Counter

import networkx as nx
from pydantic import BaseModel

from .intel import impact, network


class Plan(BaseModel):
    domain: str
    internal: int
    boundary: int
    shared: list[str]
    seams: list[str]
    waves: list[list[str]]
    risk: list[int]
    levels: list[str]
    suggested: list[str]
    cut_weight: float


def plan(g, domain):
    inside = {i for i, n in g.nodes.items() if n.domain_id == domain or i == domain}
    active = [e for e in g.edges if e.kind not in {"CONTAINS", "CO_CHANGES"}]
    inbound = [e for e in active if e.dst in inside and e.src not in inside]
    external = [e for e in active if (e.src in inside) != (e.dst in inside)]
    internal = [e for e in active if e.src in inside and e.dst in inside]
    data = {
        e.dst
        for e in active
        if e.src in inside and g.nodes[e.dst].kind in {"copybook", "table", "datafile"}
    }
    shared = data & {e.dst for e in active if e.src not in inside}
    net = nx.DiGraph()
    symbols = {
        i
        for i in inside
        if g.nodes[i].kind in {"method", "function", "paragraph", "program"}
    }
    net.add_nodes_from(symbols)
    net.add_edges_from(
        (e.src, e.dst) for e in internal if e.src in symbols and e.dst in symbols
    )
    c = nx.condensation(net)
    waves = [
        sorted(i for v in generation for i in c.nodes[v]["members"])
        for generation in nx.topological_generations(c.reverse(copy=False))
    ]
    boundary = nx.Graph()
    for e in active:
        if e.src != e.dst:
            boundary.add_edge(
                e.src,
                e.dst,
                capacity=boundary.get_edge_data(e.src, e.dst, {}).get("capacity", 0)
                + e.weight,
            )
    terminal = sum(e.weight for e in active) + 1
    boundary.add_nodes_from(["source", "sink"])
    for i in inside:
        boundary.add_edge("source", i, capacity=terminal)
    for i in set(boundary) - inside - {"source", "sink"}:
        boundary.add_edge(
            i,
            "sink",
            capacity=terminal
            if g.nodes[i].is_entry_point or g.nodes[i].is_external
            else 1,
        )
    dependencies = network(g)
    risks = [impact(g, w, dependencies, recent=False) for w in waves]
    cut, (left, _) = nx.minimum_cut(boundary, "source", "sink")
    ranks = Counter(
        e.weight and (e.dst if e.src in inside else e.src) for e in external
    )
    return Plan(
        domain=domain,
        internal=len(internal),
        boundary=len(external),
        shared=sorted(shared),
        seams=sorted({e.dst for e in inbound}),
        waves=waves,
        risk=[r.risk for r in risks],
        levels=[r.level for r in risks],
        suggested=[i for i, _ in ranks.most_common() if i in left and i not in inside][
            :8
        ],
        cut_weight=cut,
    )

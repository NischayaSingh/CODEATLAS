"""What networkx answers to many graphs, as JSON. Runs inside a copy of it."""

import json

import networkx as nx


def graph(kind, *edges, nodes=()):
    g = kind()
    g.add_nodes_from(nodes)
    for a, b, *weight in edges:
        g.add_edge(a, b, **({"weight": weight[0]} if weight else {}))
    return g


TRIANGLE = [("a", "b"), ("b", "c"), ("c", "a")]
OTHER = [("x", "y"), ("y", "z"), ("z", "x")]
STAR = [("hub", n) for n in "pqrs"]
FREE = {
    "no nodes": graph(nx.Graph),
    "one node": graph(nx.Graph, nodes="a"),
    "one node with a self-loop": graph(nx.Graph, ("a", "a")),
    "two nodes, no edge": graph(nx.Graph, nodes="ab"),
    "path a-b-c": graph(nx.Graph, ("a", "b"), ("b", "c")),
    "path a-b-c-d": graph(nx.Graph, ("a", "b"), ("b", "c"), ("c", "d")),
    "triangle": graph(nx.Graph, *TRIANGLE),
    "triangle and a node alone": graph(nx.Graph, *TRIANGLE, nodes="z"),
    "triangle with a self-loop at a": graph(nx.Graph, *TRIANGLE, ("a", "a")),
    "two triangles apart": graph(nx.Graph, *TRIANGLE, *OTHER),
    "triangle and an edge apart": graph(nx.Graph, *TRIANGLE, ("x", "y")),
    "triangle with a tail": graph(nx.Graph, *TRIANGLE, ("c", "d")),
    "star of four": graph(nx.Graph, *STAR),
    "square": graph(nx.Graph, *zip("abcd", "bcda")),
    "four nodes, all joined": nx.complete_graph(4),
    # Leaves come first, so the order in which nodes are coloured shows.
    "path 0-3-1-4-2 numbered from the ends": graph(
        nx.Graph, (0, 3), (3, 4), (4, 1), nodes=(0, 1, 2, 3, 4)
    ),
    "leaves before their centres": graph(
        nx.Graph,
        *[(0, 4), (1, 5), (4, 5), (4, 6), (5, 6), (2, 6), (3, 4)],
        nodes=range(7),
    ),
    "weights 1 and 2": graph(nx.Graph, ("a", "b", 1), ("b", "c", 2)),
}
DIRECTED = {
    "no nodes, directed": graph(nx.DiGraph),
    "one node, directed": graph(nx.DiGraph, nodes="a"),
    "one node with a self-loop, directed": graph(nx.DiGraph, ("a", "a")),
    "a->b->c": graph(nx.DiGraph, ("a", "b"), ("b", "c")),
    "a->b->d, a->c->d": graph(
        nx.DiGraph, ("a", "b"), ("b", "d"), ("a", "c"), ("c", "d")
    ),
    "a->b->c->a": graph(nx.DiGraph, *TRIANGLE),
    "a->b twice": graph(nx.MultiDiGraph, ("a", "b"), ("a", "b")),
}
BOTH = {**FREE, **DIRECTED}


def plain(value):
    if isinstance(value, (set, frozenset)):
        return sorted(value, key=str)
    if isinstance(value, nx.Graph):
        return {"nodes": sorted(value, key=str), "edges": value.number_of_edges()}
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return [plain(v) for v in value]


def outcome(call, *given):
    try:
        return json.dumps(plain(call(*given)))
    except Exception as exc:  # noqa: BLE001 - a crash is an outcome too
        return f"{type(exc).__name__}: {exc}"


def over(call, graphs):
    return {name: outcome(call, g.copy()) for name, g in graphs.items()}


def lengths(g):
    return {f"{a}-{b}": nx.dijkstra_path_length(g, a, b) for a in g for b in g}


found = {
    "density": over(nx.density, BOTH),
    "core_number": over(nx.core_number, BOTH),
    "k_core": over(nx.k_core, BOTH),
    "topological_generations": over(nx.topological_generations, BOTH),
    "topological_sort": over(nx.topological_sort, BOTH),
    "transitivity": over(nx.transitivity, FREE),
    "triangles": over(nx.triangles, FREE),
    "clustering": over(nx.clustering, FREE),
    "average_clustering": over(nx.average_clustering, FREE),
    "is_eulerian": over(nx.is_eulerian, BOTH),
    "is_semieulerian": over(nx.is_semieulerian, BOTH),
    "has_eulerian_path": over(nx.has_eulerian_path, BOTH),
    "connected_components": over(nx.connected_components, FREE),
    "number_connected_components": over(nx.number_connected_components, FREE),
    "is_connected": over(nx.is_connected, FREE),
    "is_tree": over(nx.is_tree, BOTH),
    "is_forest": over(nx.is_forest, BOTH),
    "is_biconnected": over(nx.is_biconnected, FREE),
    "greedy_color": over(nx.greedy_color, FREE),
    "dijkstra_path_length": over(
        lengths, {k: v for k, v in BOTH.items() if not k.startswith("a->")}
    ),
}
for given, args in {
    "a node that is not there": ("q", "q"),
    "a to itself": ("a", "a"),
    "a to c, no way": ("c", "a"),
}.items():
    found["dijkstra_path_length"][given] = outcome(
        nx.dijkstra_path_length, DIRECTED["a->b->c"], *args
    )
print(json.dumps(found))

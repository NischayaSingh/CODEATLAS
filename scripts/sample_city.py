"""Save this project's own map as the small city that a new visitor sees first.

    PYTHONPATH=backend .venv/bin/python scripts/sample_city.py
"""

import json
from collections import Counter
from pathlib import Path

from codeatlas.indexing.engine import index

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "frontend" / "src" / "city" / "sample.json"
LAYERS = ["api", "domain", "data", "util", "test"]
FLOORS = {"function", "method", "paragraph", "program"}


def main():
    g = index(ROOT, persist=False)
    by_path = {}
    for n in g.nodes.values():
        shown = n.path.startswith(("backend/", "frontend/", "api/", "scripts/"))
        if shown and "/fixtures/" not in n.path and not n.is_external:
            by_path.setdefault(n.path, []).append(n)
    place = {p: i for i, p in enumerate(sorted(by_path))}
    files = []
    for path in place:
        nodes = by_path[path]
        floors = [n for n in nodes if n.kind in FLOORS]
        layer = Counter(n.layer for n in floors or nodes).most_common(1)[0][0]
        doors = sum(n.is_entry_point and n.layer != "test" for n in nodes)
        lines = max(n.end_line or 1 for n in nodes)
        files.append([path, LAYERS.index(layer), lines, len(floors), doors])
    links = Counter()
    for e in g.edges:
        a, b = g.nodes[e.src].path, g.nodes[e.dst].path
        if e.kind != "CONTAINS" and a != b and a in place and b in place:
            links[place[a], place[b]] += e.weight
    text = json.dumps(
        {"files": files, "links": [[a, b, n] for (a, b), n in sorted(links.items())]},
        separators=(",", ":"),
    )
    OUT.write_text(text + "\n")
    print(f"{len(files)} files, {len(links)} links, {len(text) // 1000} kB")


if __name__ == "__main__":
    main()

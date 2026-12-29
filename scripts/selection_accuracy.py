"""Whether the AI is sent the code that an edit can break, in any project.

    python scripts/selection_accuracy.py               the projects in the local index
    python scripts/selection_accuracy.py PATH ...      these folders
    python scripts/selection_accuracy.py --edits 100   more edits of each kind

It makes random edits in memory and looks at the request for "Detect impact with AI". No
model is asked, no file is changed and no code is run. What an edit can break is taken
from the links of the map, so a use that the map does not know is not counted here.
"""

import argparse
import json
import random
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from itertools import pairwise
from pathlib import Path

from codeatlas.analysis.detect import CALLED, Desk
from codeatlas.analysis.intel import CALLABLE
from codeatlas.indexing.engine import index
from codeatlas.indexing.store import db, load

KINDS = {
    "Change a line in a function": "body",
    "Change its first line": "first",
    "Delete a function": "one",
    "Delete two neighbours": "two",
    "Delete a class": "class",
}


def users(g, above, nodes):
    """Lines outside of some definitions that use them."""
    ids, found = {n.id for n in nodes}, set()
    for key in ids:
        for e in above[key]:
            if e.src in ids or g.nodes[e.src].layer == "test" or not e.evidence:
                continue
            at = e.evidence[0]
            inside = any(
                n.path == at.path and n.start_line <= at.line <= n.end_line
                for n in nodes
            )
            if at.path in g.sources and at.line and not inside:
                found.add((at.path, at.line))
    return found


def edited(rows, nodes, kind):
    first, last = min(n.start_line for n in nodes), max(n.end_line for n in nodes)
    if kind in ("body", "first"):
        at = first if kind == "first" else min(last, first + 1)
        return [*rows[: at - 1], rows[at - 1] + " X1", *rows[at:]]
    # People take the empty lines after a function out with it.
    while last < len(rows) and not rows[last].strip():
        last += 1
    return [*rows[: first - 1], *rows[last:]]


def measure(job):
    key, folder, most = job
    g = index(Path(folder), persist=False) if folder else load(key)
    above, held, inner = defaultdict(list), defaultdict(list), defaultdict(list)
    for e in g.edges:
        if e.kind in CALLED:
            above[e.dst].append(e)
    for n in g.nodes.values():
        if n.path in g.sources and n.layer != "test" and n.start_line:
            if n.kind in CALLABLE:
                held[n.path].append(n)
            if n.parent_id:
                inner[n.parent_id].append(n)
    for found in held.values():
        found.sort(key=lambda n: (n.start_line, -n.end_line))
    ones = [[n] for found in held.values() for n in found]
    twos = [
        [a, b]
        for found in held.values()
        for a, b in pairwise(found)
        if a.end_line < b.start_line <= a.end_line + 4
    ]
    classes = [
        [n, *(m for m in inner[n.id] if m.kind in CALLABLE)]
        for n in g.nodes.values()
        if n.kind == "class" and n.path in g.sources and n.layer != "test"
    ]
    scores = {}
    for name, kind in KINDS.items():
        groups = {"two": twos, "class": classes}.get(kind, ones)
        groups = [(x, u) for x in groups if (u := users(g, above, x))]
        random.Random(7).shuffle(groups)
        edits = reached = uses = sent = told = 0
        for nodes, wanted in groups[:most]:
            path = nodes[0].path
            text = "\n".join(edited(g.sources[path].splitlines(), nodes, kind)) + "\n"
            desk = Desk(g, {path: text})
            seen = sum(shown(desk, *at) for at in wanted)
            edits, reached = edits + 1, reached + bool(seen)
            uses, sent = uses + len(wanted), sent + seen
            named = {n.rpartition("(")[2].rstrip(")") for n in desk.unsent}
            told += sum(f"{p}:{n}" in named for p, n in wanted if not shown(desk, p, n))
        scores[name] = [edits, reached, uses, sent, told]
    return g.name, len(g.sources), scores


def shown(desk, path, line):
    """Whether the request has a line of the original, wherever the draft has it now."""
    now = desk.moved(path, line)
    return any(
        p.path == path and p.first <= (now if p.version == "draft" else line) <= p.last
        for p in desk.pieces
    )


def out_of(n, of):
    return f"{n} of {of} ({round(100 * n / of)}%)" if of else "none"


def main():
    options = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    options.add_argument("folders", nargs="*")
    options.add_argument("--edits", type=int, default=30, help="of each kind")
    options.add_argument("--json", action="store_true")
    chosen = options.parse_args()
    if chosen.folders:
        jobs = [("", f, chosen.edits) for f in chosen.folders]
    else:
        with db() as conn:
            known = conn.execute("select id from repos order by length(graph)")
            jobs = [(row[0], "", chosen.edits) for row in known.fetchall()]
    total = {name: [0] * 5 for name in KINDS}
    with ProcessPoolExecutor(4) as pool:
        for project, files, scores in pool.map(measure, jobs):
            if chosen.json:
                print(json.dumps({"project": project, "files": files, **scores}))
            else:
                print(f"{project} ({files} files)")
            for name, s in scores.items():
                total[name] = [a + b for a, b in zip(total[name], s)]
                if not chosen.json and s[0]:
                    print(f"  {name:29} {out_of(s[1], s[0])}")
    print(
        "\nEdits where the AI gets code that uses what was edited, then all such uses:"
    )
    for name, (edits, reached, uses, sent, told) in total.items():
        print(f"  {name:29} {out_of(reached, edits):20} {out_of(sent, uses)}, ", end="")
        print(f"{told} of the other {uses - sent} named")


if __name__ == "__main__":
    main()

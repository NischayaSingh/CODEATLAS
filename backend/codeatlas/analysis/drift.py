"""How the architecture moves away from what the team agreed on.

The agreed state is a file in the project, `.codeatlas-baseline.json`, so that it has a
history and is reviewed like any other change. What is in it is known. What is not in it
is new, and is shown with the line that causes it.
"""

import json
from pathlib import Path

from pydantic import BaseModel, Field

from ..indexing.engine import index
from .guardian import cycles, forbidden, rules_of
from .intel import network

NAME = ".codeatlas-baseline.json"


class Finding(BaseModel):
    kind: str  # rule, cycle or link
    text: str
    path: str = ""
    line: int = 0


class Drift(BaseModel):
    new: list[Finding] = Field(default_factory=list)
    known: list[Finding] = Field(default_factory=list)
    gone: list[str] = Field(default_factory=list)  # agreed on, and no longer there


def folder(path):
    """The part of the project that a file belongs to: its first two folders."""
    return "/".join(path.split("/")[:-1][:2]) or "."


def state(g, rules):
    """The structure of a project as findings, each under a name that stays the same
    while the code around it is edited."""
    found = {}

    def add(kind, key, text, edge=None):
        at = edge.evidence[0] if edge and edge.evidence else None
        found.setdefault(
            f"{kind}: {key}",
            Finding(
                kind=kind,
                text=text,
                path=at.path if at else "",
                line=at.line if at else 0,
            ),
        )

    edges = {(e.src, e.kind, e.dst): e for e in g.edges}
    for a, kind, b in forbidden(rules, g):
        verb = kind.lower().replace("_", " ")
        text = f"{g.nodes[a].name} {verb} {g.nodes[b].name}, which a rule forbids"
        add("rule", f"{a} {kind} {b}", text, edges.get((a, kind, b)))
    net = network(g)
    for group in cycles(net):
        # Code that calls itself or its neighbours in one file is no design problem.
        if len({g.nodes[i].path for i in group}) < 2:
            continue
        inside = net.subgraph(group).edges
        a, b = min(
            (pair for pair in inside if g.nodes[pair[0]].path != g.nodes[pair[1]].path),
            default=(None, None),
        )
        files = sorted({g.nodes[i].path for i in group})
        more = f" and {len(files) - 4} more" if len(files) > 4 else ""
        text = f"{', '.join(files[:4])}{more} depend on each other in a circle"
        add("cycle", " ".join(files), text, net[a][b]["edge"] if a else None)
    for e in g.edges:
        a, b = g.nodes[e.src], g.nodes[e.dst]
        if (
            e.kind == "CONTAINS"
            or not a.path
            or not b.path
            or "test"
            in (
                a.layer,
                b.layer,
            )
        ):
            continue
        # A guess is no ground for an objection.
        if e.confidence < 1:
            continue
        one, two = folder(a.path), folder(b.path)
        if one != two:
            add("link", f"{one} -> {two}", f"{one} uses {two}", e)
    return found


def approve(root):
    """Writes down the structure as it is, which somebody then commits."""
    found = state(index(root, persist=False), rules_of(root))
    target = Path(root) / NAME
    target.write_text(
        json.dumps({"version": 1, "accepted": sorted(found)}, indent=2) + "\n",
        encoding="utf-8",
    )
    return target, len(found)


def drift(root) -> Drift | None:
    """What differs from the agreed state, or None when nothing was agreed on."""
    file = Path(root) / NAME
    if not file.exists():
        return None
    try:
        accepted = json.loads(file.read_text(encoding="utf-8"))["accepted"]
        accepted = {str(k) for k in accepted}
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError(f"{NAME} could not be read. Approve it again.") from exc
    found = state(index(root, persist=False), rules_of(root))
    order = {"rule": 0, "cycle": 1, "link": 2}

    def ranked(keys):
        return [found[k] for k in sorted(keys, key=lambda k: (order[found[k].kind], k))]

    return Drift(
        new=ranked(found.keys() - accepted),
        known=ranked(found.keys() & accepted),
        gone=sorted(accepted - found.keys()),
    )


def told(result):
    """The outcome as text for a terminal or a build log."""
    lines = []
    if result.new:
        lines.append(f"{len(result.new)} new since the baseline was approved:")
        for f in result.new:
            at = f"  ({f.path}:{f.line})" if f.path else ""
            lines.append(f"  - {f.text}{at}")
    else:
        lines.append("Nothing new since the baseline was approved.")
    broken = sum(f.kind != "link" for f in result.known)
    lines.append(
        f"{len(result.known)} known, of which {broken} break a rule or form a circle."
    )
    if result.gone:
        lines.append(f"{len(result.gone)} no longer there. Approve again to drop them.")
    return "\n".join(lines)

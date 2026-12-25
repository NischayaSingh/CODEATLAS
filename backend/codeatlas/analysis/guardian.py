import io
import subprocess
import tarfile
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

import networkx as nx
import yaml

from ..indexing.engine import ADAPTERS, SKIP, index
from .intel import network, read_diff, revision_diff
from .report import Design, build


def at_revision(root, ref):
    if ref.startswith("-"):
        raise ValueError("Invalid revision")
    run = subprocess.run(
        ["git", "-C", str(root), "archive", "--format=tar", ref],
        capture_output=True,
        check=False,
    )
    if run.returncode:
        raise ValueError(f"This project's folder is not in version {ref[:12]}.")
    raw = run.stdout
    with TemporaryDirectory() as tmp, tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        # A package is imported by its folder name, so the copy keeps it.
        dest = Path(tmp) / Path(root).resolve().name
        dest.mkdir()
        for item in archive:
            p = Path(item.name)
            if (
                item.isfile()
                and item.size <= 1000000
                and p.suffix.lower() in ADAPTERS
                and not SKIP.intersection(p.parts)
                and not p.is_absolute()
                and ".." not in p.parts
            ):
                f = dest / p
                f.parent.mkdir(exist_ok=True, parents=True)
                f.write_bytes(archive.extractfile(item).read())
        return index(dest, persist=False)


def renamed(old, new):
    """What code was called in the old version, when only its name or place changed."""
    gone = [n for i, n in old.nodes.items() if i not in new.nodes and n.path]
    come = [n for i, n in new.nodes.items() if i not in old.nodes and n.path]
    names = {}
    for alike in (lambda n: (n.kind, n.name), lambda n: (n.kind, n.path)):
        before, after = defaultdict(list), defaultdict(list)
        used = set(names.values())
        for n in gone:
            if n.id not in used:
                before[alike(n)].append(n.id)
        for n in come:
            if n.id not in names:
                after[alike(n)].append(n.id)
        for key, ids in after.items():
            if len(ids) == 1 and len(before[key]) == 1:
                names[ids[0]] = before[key][0]
    return names


def new_cycles(before, after, names):
    """Circles that need a link the old version did not have."""

    def was(i):
        return names.get(i, i)

    known = cycles(before)
    return sorted(
        group
        for group in cycles(after)
        if tuple(sorted(map(was, group))) not in known
        and any(
            not before.has_edge(was(a), was(b)) for a, b in after.subgraph(group).edges
        )
    )


def boundary(g):
    """Links that cross from one domain to another."""
    return {
        (e.src, e.kind, e.dst)
        for e in g.edges
        if e.kind != "CONTAINS"
        and g.nodes[e.src].domain_id
        and g.nodes[e.dst].domain_id
        and g.nodes[e.src].domain_id != g.nodes[e.dst].domain_id
    }


def cycles(net):
    return {
        tuple(sorted(c)) for c in nx.strongly_connected_components(net) if len(c) > 1
    }


def forbidden(root, g):
    """Links that the project's own .codeatlas.yml does not allow."""
    config = Path(root) / ".codeatlas.yml"
    if not config.exists():
        return []
    try:
        rules = (yaml.safe_load(config.read_text()) or {}).get("forbid") or []
        rules = [(rule["from"], rule["kind"], rule["to"]) for rule in rules]
    except (yaml.YAMLError, AttributeError, KeyError, TypeError) as exc:
        raise ValueError(
            "The project's .codeatlas.yml could not be read. Each rule under "
            "“forbid” needs from, kind and to."
        ) from exc
    return [
        [e.src, e.kind, e.dst]
        for e in g.edges
        for rule in rules
        if (g.nodes[e.src].layer, e.kind, g.nodes[e.dst].layer) == rule
    ]


def compare(root, base, head):
    """The change report for two revisions, with the lists Guardian has always given."""
    patch = revision_diff(root, base, head)
    old = at_revision(root, base)
    new = at_revision(root, head)
    net = network(new)
    names = renamed(old, new)
    known = boundary(old)
    crossings = sorted(
        (a, kind, b)
        for a, kind, b in boundary(new)
        if (names.get(a, a), kind, names.get(b, b)) not in known
    )
    circles = new_cycles(network(old), net, names)
    violations = forbidden(root, new)
    before = forbidden(root, old)

    def link(row):
        a, kind, b = row
        return (
            f"{new.nodes[a].name} {kind.lower().replace('_', ' ')} {new.nodes[b].name}"
        )

    design = Design(
        violations=[
            link(row)
            for row in violations
            if [names.get(row[0], row[0]), row[1], names.get(row[2], row[2])]
            not in before
        ],
        crossings=[link(row) for row in crossings],
        cycles=[" → ".join(new.nodes[i].name for i in row) for row in circles],
    )
    reading = read_diff(new, patch)
    report = build(new, reading.ids, net, reading, design)
    return report, {
        "new_cross_domain": crossings,
        "new_cyclic_components": circles,
        "violations": violations,
    }


def review(root, base, head):
    report, lists = compare(root, base, head)
    return {
        **report.impact.model_dump(),
        **lists,
        "report": report.model_dump(exclude={"impact"}),
    }


def markdown(report):
    return report["report"]["markdown"]

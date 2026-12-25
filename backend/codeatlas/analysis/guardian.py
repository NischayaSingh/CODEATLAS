import io
import subprocess
import tarfile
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
    raw = subprocess.check_output(
        ["git", "-C", str(root), "archive", "--format=tar", ref]
    )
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
    rules = (yaml.safe_load(config.read_text()) or {}).get("forbid", [])
    return [
        [e.src, e.kind, e.dst]
        for e in g.edges
        for rule in rules
        if (g.nodes[e.src].layer, e.kind, g.nodes[e.dst].layer)
        == (rule["from"], rule["kind"], rule["to"])
    ]


def compare(root, base, head):
    """The change report for two revisions, with the lists Guardian has always given."""
    patch = revision_diff(root, base, head)
    old = at_revision(root, base)
    new = at_revision(root, head)
    net = network(new)
    crossings = sorted(boundary(new) - boundary(old))
    circles = sorted(cycles(net) - cycles(network(old)))
    violations = forbidden(root, new)
    before = forbidden(root, old)

    def link(row):
        a, kind, b = row
        return (
            f"{new.nodes[a].name} {kind.lower().replace('_', ' ')} {new.nodes[b].name}"
        )

    design = Design(
        violations=[link(row) for row in violations if row not in before],
        crossings=[link(row) for row in crossings],
        cycles=[" → ".join(new.nodes[i].name for i in row) for row in circles],
    )
    reading = read_diff(new, patch)
    report = build(new, reading.ids, net, reading.notes(), design)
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

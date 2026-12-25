import io
import subprocess
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory

import networkx as nx
import yaml

from ..indexing.engine import ADAPTERS, SKIP, index
from .intel import diff_nodes, impact, network, revision_diff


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


def review(root, base, head):
    patch = revision_diff(root, base, head)
    old = at_revision(root, base)
    new = at_revision(root, head)
    change = impact(new, diff_nodes(new, patch))

    def boundary(g):
        return {
            (e.src, e.kind, e.dst)
            for e in g.edges
            if e.kind != "CONTAINS"
            and g.nodes[e.src].domain_id
            and g.nodes[e.dst].domain_id
            and g.nodes[e.src].domain_id != g.nodes[e.dst].domain_id
        }

    def cycles(g):
        return {
            tuple(sorted(c))
            for c in nx.strongly_connected_components(network(g))
            if len(c) > 1
        }

    config = Path(root) / ".codeatlas.yml"
    rules = (
        (yaml.safe_load(config.read_text()) or {}).get("forbid", [])
        if config.exists()
        else []
    )
    violations = []
    for e in new.edges:
        a, b = new.nodes[e.src], new.nodes[e.dst]
        for rule in rules:
            if (a.layer, e.kind, b.layer) == (rule["from"], rule["kind"], rule["to"]):
                violations.append([a.id, e.kind, b.id])
    return {
        **change.model_dump(),
        "new_cross_domain": sorted(boundary(new) - boundary(old)),
        "new_cyclic_components": sorted(cycles(new) - cycles(old)),
        "violations": violations,
    }


def markdown(report):
    lines = [
        "## CodeAtlas Guardian",
        f"Risk {report['risk']}/100 · {len(report['affected'])} affected symbols",
    ]
    for key in ["entries", "new_cross_domain", "new_cyclic_components", "violations"]:
        lines.append(f"### {key.replace('_', ' ').title()} ({len(report[key])})")
        for row in report[key][:15]:
            label = row if isinstance(row, str) else " → ".join(row)
            lines.append("- `" + label.replace("`", "").replace("\n", " ")[:400] + "`")
    return "\n".join(lines)

"""Generate a layered application-architecture diagram from the indexed graph.

Three abstraction levels share one shape: folders (overview), files and programs
(components), and the symbols inside one component (focus).
"""

import sys
from collections import Counter, defaultdict
from pathlib import PurePosixPath

from pydantic import BaseModel, Field

from ..models import Graph

STORES = {"table", "datafile", "common_block"}
MEMBERS = {"function", "method", "paragraph", "class", "jcl_step"}
CAP = 12
TIERS = {
    "entry": ("Entry points", "Routes, transactions, jobs and main programs"),
    "interface": ("Interface", "Request handlers and online programs"),
    "service": ("Business logic", "Services, rules and batch processing"),
    "data": ("Data access", "Persistence code"),
    "shared": ("Shared definitions", "Utilities, copybooks and common types"),
    "stores": ("Data stores", "Tables, files and shared blocks"),
    "external": ("External systems", "Libraries, platforms and remote hosts"),
    "callers": ("Used by", "Upstream components that depend on this one"),
    "inside": ("Inside", "Symbols defined in this component"),
    "callees": ("Uses", "Downstream components, data and external systems"),
}
# Standard-library modules that reach outside the process are worth showing.
PLATFORM = {
    "sqlite3",
    "socket",
    "subprocess",
    "smtplib",
    "ftplib",
    "http",
    "urllib",
    "imaplib",
}


class Component(BaseModel):
    id: str
    label: str
    detail: str = ""
    tier: str
    kind: str
    node_id: str = ""
    paths: list[str] = Field(default_factory=list)
    symbols: int = 0
    complexity: int = 0


class Link(BaseModel):
    src: str
    dst: str
    count: int
    kinds: list[str]


class Tier(BaseModel):
    id: str
    label: str
    hint: str


class Architecture(BaseModel):
    level: str
    focus: str = ""
    focus_label: str = ""
    tiers: list[Tier]
    components: list[Component]
    links: list[Link]
    hidden_tests: int = 0
    grouped: bool = False


# Parts of Node.js itself, apart from those that reach another system.
NODE = set(
    """assert async_hooks buffer cluster console constants crypto diagnostics_channel events
    fs inspector module os path perf_hooks process punycode querystring readline repl
    stream string_decoder sys test timers tty url util v8 vm wasi worker_threads
    zlib""".split()
)


def library(node, imported, lang):
    """Name the external system behind a reference, or "" for unknown calls."""
    name = node.qualname
    if lang == "cbl":
        return name
    if lang == "java":
        parts = name.split(".")
        if parts[0] in ("java", "javax") or len(parts) < 3 or not parts[0].islower():
            return ""
        return ".".join(parts[:2])
    root = name.split(".")[0]
    if root not in imported:
        return ""
    if lang in ("ts", "sol"):
        return "" if root in NODE else root
    if root in sys.stdlib_module_names and root not in PLATFORM:
        return ""
    return root


def folder_groups(paths, limit):
    """Group paths by the deepest folder depth that yields at most `limit` groups."""
    best = {p: p.split("/")[0] if "/" in p else "(root)" for p in paths}
    for depth in range(2, 8):
        groups = {
            p: "/".join(p.split("/")[:-1][:depth]) or "(root)" for p in sorted(paths)
        }
        if len(set(groups.values())) > limit:
            break
        best = groups
    return best


def files_of(g):
    files = defaultdict(list)
    for n in g.nodes.values():
        if n.path in g.sources and n.kind not in {"domain", "package"}:
            files[n.path].append(n)
    return files


def tiers(g: Graph) -> dict[str, str]:
    """The layer each file belongs to. The diagram, the city and the 3D map all use
    this, so a file is never one thing here and another there."""
    online, batch, touching, calling = set(), set(), set(), set()
    for e in g.edges:
        a, b = g.nodes[e.src], g.nodes[e.dst]
        if e.kind == "EXECUTES" and b.path:
            (online if a.kind == "cics_txn" else batch).add(b.path)
        if b.kind in STORES and a.path:
            touching.add(a.path)
        if (
            a.path
            and b.path
            and a.path != b.path
            and e.kind in {"CALLS", "REFERS_TO", "PERFORMS"}
        ):
            calling.add(a.path)

    def tier(path, nodes):
        # A file that only declares a launcher (JCL, CSD) is where work starts.
        if PurePosixPath(path).suffix.lower() in {".jcl", ".proc", ".csd"}:
            return "entry"
        kinds = {n.kind for n in nodes}
        layer = Counter(n.layer for n in nodes if n.kind != "endpoint").most_common(1)
        layer = layer[0][0] if layer else "domain"
        if "endpoint" in kinds or path in online or layer == "api":
            return "interface"
        if kinds & {"copybook", "field"} or layer == "util":
            return "shared"
        if path in batch or layer == "service":
            return "service"
        if layer == "data":
            return "data"
        if path in touching and path not in calling:
            return "data"
        if any(n.is_entry_point for n in nodes):
            return "interface"
        return "service"

    return {path: tier(path, nodes) for path, nodes in files_of(g).items()}


def architecture(
    g: Graph,
    level: str = "components",
    focus: str = "",
    tests: bool = False,
    full: bool = False,
) -> Architecture:
    """With `full`, crowded tiers stay unfolded so every component is named."""
    files = files_of(g)
    test_files = {
        p for p, nodes in files.items() if any(n.layer == "test" for n in nodes)
    }
    shown = set(files) if tests else set(files) - test_files
    names = Counter(PurePosixPath(p).name for p in shown)

    def title(path):
        """A file's name, with its folder when others are called the same."""
        file = PurePosixPath(path)
        parent = file.parent.name if names[file.name] > 1 else ""
        return f"{parent}/{file.name}" if parent else file.name

    imported = set()
    # Names that belong to this repository are never external systems.
    internal = {g.name} | {p.split("/")[0].rsplit(".", 1)[0] for p in g.sources}
    internal |= {
        ".".join(n.qualname.split(".")[:2])
        for n in g.nodes.values()
        if n.lang == "java" and n.path
    }
    named = set()
    for e in g.edges:
        a, b = g.nodes[e.src], g.nodes[e.dst]
        if a.lang == "cbl" and b.is_external and e.kind in {"COPIES", "CALLS_PROGRAM"}:
            # Keep literal program and member names, not dynamic variables.
            for ev in e.evidence:
                literal = (
                    f"'{b.qualname}'" in ev.snippet or f'"{b.qualname}"' in ev.snippet
                )
                if e.kind == "COPIES" or literal:
                    named.add(b.qualname)
        if e.kind == "IMPORTS" and b.is_external:
            imported.add(b.qualname.split(".")[0])

    layers = tiers(g)
    launchers = {p for p in shown if layers[p] == "entry"}
    code = shown - launchers

    groups = {}
    if level == "overview" and not focus:
        groups = folder_groups(code, 24)
    elif not focus and len(code) > 220:
        groups = folder_groups(code, 40)

    def file_unit(path):
        return "group:" + groups[path] if path in groups else "file:" + path

    components = {}

    def primary(path):
        order = ["program", "copybook", "module", "class", "file"]
        nodes = [n for n in files[path] if n.kind in order]
        return min(
            nodes, key=lambda n: (order.index(n.kind), n.start_line), default=None
        )

    def add_file(path, tier=None):
        identity = file_unit(path)
        symbols = [n for n in files[path] if n.kind in MEMBERS]
        worst = max((n.metrics.complexity for n in files[path]), default=0)
        item = components.get(identity)
        if not item:
            node = primary(path)
            grouped = identity.startswith("group:")
            name = title(path)
            components[identity] = item = Component(
                id=identity,
                label=groups[path] if grouped else name,
                detail="" if grouped else str(PurePosixPath(path).parent),
                tier=tier or layers[path],
                kind="folder"
                if grouped
                else node.kind
                if node and node.kind in {"program", "copybook"}
                else "module",
                node_id="" if grouped or not node else node.id,
            )
        if path in item.paths:
            return identity
        item.paths.append(path)
        item.symbols += len(symbols)
        item.complexity = max(item.complexity, worst)
        return identity

    def add_store(node, tier):
        identity = "node:" + node.id
        components.setdefault(
            identity,
            Component(
                id=identity,
                label=node.name,
                tier=tier,
                kind=node.kind,
                node_id=node.id,
                detail=node.kind.replace("_", " "),
            ),
        )
        return identity

    def add_external(name, tier, node):
        identity = "ext:" + name
        components.setdefault(
            identity,
            Component(
                id=identity,
                label=name,
                tier=tier,
                kind="external",
                node_id=node.id,
                detail="remote host" if name in hosts else "external",
            ),
        )
        return identity

    focus_paths = set()
    if focus.startswith("file:"):
        focus_paths = {focus[5:]} & files.keys()
    elif focus.startswith(("group:", "more:")):
        base = architecture(g, level, "", tests)
        focus_paths = {p for c in base.components if c.id == focus for p in c.paths}
        if not focus_paths and focus.startswith("group:"):
            folder = focus[6:]
            focus_paths = {p for p in code if str(PurePosixPath(p).parent) == folder}

    unit_of = {}
    if focus_paths:
        single = len(focus_paths) == 1
        for path in sorted(focus_paths):
            if single:
                for n in files[path]:
                    if n.kind in MEMBERS or n.kind == "endpoint":
                        identity = "node:" + n.id
                        components[identity] = Component(
                            id=identity,
                            label=n.name,
                            detail=f"line {n.start_line}",
                            tier="inside",
                            kind=n.kind,
                            node_id=n.id,
                            complexity=n.metrics.complexity,
                        )
                        unit_of[n.id] = identity
            else:
                identity = add_file(path, "inside")
                unit_of.update({n.id: identity for n in files[path]})

    hosts = {g.nodes[e.dst].qualname for e in g.edges if e.kind == "HTTP_CALLS"}

    def locate(node, lang, other_tier=None):
        """The component that stands for `node`, creating it on first use."""
        if node.id in unit_of:
            return unit_of[node.id]
        if node.kind in STORES:
            return add_store(node, other_tier or "stores")
        if node.is_external:
            name = (
                node.qualname
                if node.qualname in hosts
                else library(node, imported, lang)
            )
            if name in internal or (lang == "cbl" and name not in named):
                name = ""
            return add_external(name, other_tier or "external", node) if name else ""
        if node.path in focus_paths:
            return ""
        if node.path in code:
            return add_file(node.path, other_tier)
        return ""

    links = defaultdict(Counter)

    def connect(a, b, kind, weight=1):
        if a and b and a != b:
            links[a, b][kind] += weight

    if not focus_paths:
        for path in sorted(code):
            if any(
                n.kind in MEMBERS | {"copybook", "program", "endpoint"}
                or n.is_entry_point
                for n in files[path]
            ):
                add_file(path)

    for e in g.edges:
        if e.kind in {"CONTAINS", "CO_CHANGES"}:
            continue
        a, b = g.nodes[e.src], g.nodes[e.dst]
        if focus_paths:
            inside_a, inside_b = a.path in focus_paths, b.path in focus_paths
            if not (inside_a or inside_b):
                continue
            left = locate(a, a.lang, None if inside_a else "callers")
            right = locate(b, a.lang, None if inside_b else "callees")
            connect(left, right, e.kind, e.weight)
        else:
            if (a.path and a.path not in shown) or (b.path and b.path not in shown):
                continue
            if a.path in launchers:
                continue
            left = locate(a, a.lang)
            right = locate(b, a.lang) if left else ""
            connect(left, right, e.kind, e.weight)

    # Entry points sit above the components they start.
    if not focus_paths:
        entries = [
            n
            for n in g.nodes.values()
            if n.is_entry_point
            and n.path in shown
            and n.kind
            in {"endpoint", "cics_txn", "jcl_job", "program", "function", "method"}
        ]
        kinds = {"ROUTES_TO", "EXECUTES"}
        targets = defaultdict(set)
        for e in g.edges:
            if e.kind in kinds:
                targets[e.src].add(g.nodes[e.dst].path)
        for n in list(entries):
            if n.kind == "jcl_job":
                for child in g.nodes.values():
                    if child.parent_id == n.id:
                        targets[n.id] |= targets.get(child.id, set())
        if len(entries) > CAP and not full:
            by_file = defaultdict(list)
            for n in entries:
                by_file[n.path].append(n)
        else:
            by_file = {n.id: [n] for n in entries}
        for key, group in sorted(by_file.items()):
            first = group[0]
            identity = "entry:" + key
            many = len(group) > 1
            components[identity] = Component(
                id=identity,
                label=f"{len(group)} in {title(key)}" if many else first.name,
                detail=", ".join(n.name for n in group[:3])
                if many
                else first.kind.replace("_", " "),
                tier="entry",
                kind="entry" if many else first.kind,
                node_id="" if many else first.id,
                paths=[first.path],
            )
            reached = set()
            for n in group:
                reached |= targets.get(n.id, set()) or (
                    {n.path} if n.path in code else set()
                )
            for path in reached & code:
                if file_unit(path) in components:
                    connect(identity, file_unit(path), "STARTS")

    # Simplify crowded tiers by folding the least connected components together.
    degree = Counter()
    for (a, b), kinds in links.items():
        degree[a] += sum(kinds.values())
        degree[b] += sum(kinds.values())
    by_tier = defaultdict(list)
    for c in components.values():
        by_tier[c.tier].append(c)
    folded = {}
    limit = CAP if not focus_paths else 30
    if not full and not focus.startswith("more:"):
        for tier, members in by_tier.items():
            if len(members) <= limit:
                continue
            members.sort(key=lambda c: (-degree[c.id], c.label))
            rest = members[limit - 1 :]
            identity = "more:" + tier
            components[identity] = Component(
                id=identity,
                label=f"+{len(rest)} more",
                detail=", ".join(c.label for c in rest[:3]) + "…",
                tier=tier,
                kind="collapsed",
                paths=[p for c in rest for p in c.paths],
                symbols=sum(c.symbols for c in rest),
            )
            for c in rest:
                folded[c.id] = identity
                del components[c.id]
    merged = defaultdict(Counter)
    for (a, b), kinds in links.items():
        a, b = folded.get(a, a), folded.get(b, b)
        if a != b and a in components and b in components:
            merged[a, b].update(kinds)

    used = {c.tier for c in components.values()}
    order = ["callers", "inside", "callees"] if focus_paths else list(TIERS)
    label = ""
    if focus_paths:
        label = (
            next(iter(focus_paths)) if len(focus_paths) == 1 else focus.split(":", 1)[1]
        )
    return Architecture(
        level="focus" if focus_paths else level,
        focus=focus if focus_paths else "",
        focus_label=label,
        tiers=[
            Tier(id=t, label=TIERS[t][0], hint=TIERS[t][1]) for t in order if t in used
        ],
        components=sorted(
            components.values(), key=lambda c: (-degree[c.id], c.label, c.id)
        ),
        links=[
            Link(src=a, dst=b, count=sum(k.values()), kinds=sorted(k))
            for (a, b), k in sorted(merged.items())
        ],
        hidden_tests=0 if tests else len(test_files),
        grouped=bool(groups),
    )

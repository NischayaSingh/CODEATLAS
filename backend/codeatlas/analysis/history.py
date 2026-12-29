import re
import subprocess
import tempfile
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from functools import lru_cache, partial
from itertools import combinations
from pathlib import Path

import networkx as nx
from pydantic import BaseModel

from ..models import Edge, Evidence, Graph


def git(root, *args):
    # Without quotepath=off, Git escapes file names that are not plain English.
    return subprocess.run(
        ["git", "-C", str(root), "-c", "core.quotepath=off", *args],
        capture_output=True,
        check=False,
    )


class Commit(BaseModel):
    sha: str
    date: str
    author: str
    message: str


def commits(root, limit=300):
    # Only commits that touched this folder: a project may be one part of a
    # larger repository.
    data = git(
        root, "log", "-n", str(limit), "--format=%H%x09%aI%x09%an%x09%s", "--", "."
    ).stdout.decode(errors="replace")
    rows = [
        Commit(sha=a, date=b, author=c, message=d)
        for a, b, c, d in (
            line.split("\t", 3) for line in data.splitlines() if line.count("\t") >= 3
        )
    ]
    return list(
        reversed(
            [rows[round(i * (len(rows) - 1) / 29)] for i in range(30)]
            if len(rows) > 30
            else rows
        )
    )


def enrich(root, g):
    raw = git(
        root,
        "log",
        "-n",
        "300",
        "--relative",
        "--format=@@%at%x09%an",
        "--numstat",
        "--",
        ".",
    ).stdout.decode(errors="replace")
    authors = defaultdict(Counter)
    touches = Counter()
    churn = Counter()
    pairs = Counter()
    changed = []
    cutoff = (datetime.now(timezone.utc) - timedelta(days=90)).timestamp()
    recent = False
    author = ""

    def flush():
        if len(changed) <= 100:
            pairs.update(combinations(sorted(set(changed)), 2))

    for line in raw.splitlines():
        if line.startswith("@@") and "\t" in line:
            flush()
            changed = []
            timestamp, author = line[2:].split("\t", 1)
            recent = int(timestamp) > cutoff
        elif line.count("\t") == 2:
            a, b, p = line.split("\t")
            if p in g.sources:
                authors[p][author] += 1
                touches[p] += 1
                changed.append(p)
                if recent and a.isdigit() and b.isdigit():
                    churn[p] += int(a) + int(b)
    flush()
    max_churn = max(churn.values(), default=1) or 1
    max_complexity = (
        max((n.metrics.complexity for n in g.nodes.values()), default=1) or 1
    )
    for n in g.nodes.values():
        p = n.path
        if p and touches[p]:
            m = n.metrics
            m.commits = touches[p]
            m.authors = len(authors[p])
            m.top_author_share = authors[p].most_common(1)[0][1] / touches[p]
            m.churn_90d = churn[p]
            m.hotspot_score = churn[p] / max_churn * m.complexity / max_complexity
    files = {n.path: n for n in g.nodes.values() if n.kind == "file"}
    static = {
        tuple(sorted([g.nodes[e.src].path, g.nodes[e.dst].path]))
        for e in g.edges
        if e.kind != "CONTAINS"
    }
    for (a, b), count in pairs.items():
        if (
            count >= 5
            and count / max(touches[a], touches[b]) >= 0.3
            and (a, b) not in static
            and a in files
            and b in files
        ):
            g.edges.append(
                Edge(
                    id=f"co:{a}:{b}",
                    src=files[a].id,
                    dst=files[b].id,
                    kind="CO_CHANGES",
                    confidence=1,
                    resolution="git",
                    weight=count,
                    evidence=[
                        Evidence(
                            path=a, line=1, snippet=f"{count} shared commits with {b}"
                        )
                    ],
                )
            )


@lru_cache(maxsize=128)
def blamed(root, path, revision, day, digest):
    """The commit of the last year that each line of a file dates from, by line.

    `day` and `digest` only keep an answer from outliving the day or the file.
    """
    since = int((datetime.now(timezone.utc) - timedelta(days=365)).timestamp())
    try:
        run = subprocess.run(
            ["git", "-C", str(root), "blame", "-w", "--porcelain", f"--since={since}"]
            + ([revision] if revision else [])
            + ["--", path],
            capture_output=True,
            check=False,
            timeout=5,
        )
    except subprocess.TimeoutExpired:
        return {}
    older, rows, commit = {"0" * 40}, {}, ""
    for line in run.stdout.decode(errors="replace").split("\n"):
        found = re.match(r"([0-9a-f]{40}) \d+ (\d+)", line)
        if found:
            commit = found[1]
            rows[int(found[2])] = commit
        elif line == "boundary":
            older.add(commit)
    return {n: c for n, c in rows.items() if c not in older}


def recent_changes(root, nodes, sources, revision="", skip=frozenset()):
    """The most often changed of some functions, and its commits in the last year."""
    until = time.monotonic() + 6
    today = datetime.now(timezone.utc).date()
    best = None, 0
    paths = sorted({n.path for n in nodes})[:12]
    for path in paths:
        if time.monotonic() > until:
            break
        lines = blamed(root, path, revision, today, hash(sources.get(path)))
        for n in nodes:
            if n.path != path:
                continue
            found = {lines.get(i) for i in range(n.start_line, n.end_line + 1)}
            times = len(found - skip - {None})
            if times > best[1]:
                best = n, times
    return best


def past(g):
    """Asks Git how often code changed, for a project that is a checkout here."""
    from ..indexing.store import root_for, workspace

    if workspace.get():
        return None
    try:
        root = root_for(g.id)
    except KeyError:
        return None
    return partial(recent_changes, root, sources=g.sources)


def snapshot(root, repo, sha):
    from ..indexing.engine import ADAPTERS, SKIP, VERSION, db, index

    # A snapshot read by an older analyzer would compare as changed code.
    cached = VERSION + ":" + sha
    with db() as conn:
        conn.execute(
            "create table if not exists snapshots(repo text, sha text, graph text, primary key(repo,sha))"
        )
        row = conn.execute(
            "select graph from snapshots where repo=? and sha=?", (repo, cached)
        ).fetchone()
        if row:
            return Graph.model_validate_json(row[0])
    # Callers resolve branch names before accessing the immutable snapshot cache.
    if (
        len(sha) != 40
        and len(sha) != 64
        or any(c not in "0123456789abcdef" for c in sha)
    ):
        raise KeyError(sha)
    entries = git(root, "ls-tree", "-rlz", sha, "--", ".").stdout.split(b"\0")
    with tempfile.TemporaryDirectory() as tmp:
        # A package is imported by its folder name, so the copy keeps it.
        dest = Path(tmp) / Path(root).name
        dest.mkdir()
        for entry in filter(None, entries):
            meta, name = entry.split(b"\t", 1)
            mode, kind, oid, size = meta.split()
            p = Path(name.decode(errors="surrogateescape"))
            if (
                mode not in {b"100644", b"100755"}
                or p.is_absolute()
                or ".." in p.parts
                or set(p.parts) & SKIP
                or p.suffix.lower() not in ADAPTERS
                or int(size) > 1_000_000
            ):
                continue
            f = dest / p
            f.parent.mkdir(exist_ok=True, parents=True)
            f.write_bytes(git(root, "cat-file", "blob", oid.decode()).stdout)
        graph = index(dest, persist=False)
    graph.id = repo
    graph.name = Path(root).name
    with db() as conn:
        conn.execute(
            "delete from snapshots where repo=? and sha not like ?",
            (repo, VERSION + ":%"),
        )
        conn.execute(
            "insert or replace into snapshots values(?,?,?)",
            (repo, cached, graph.model_dump_json()),
        )
    return graph


def drift(g):
    net = nx.DiGraph()
    cross = 0
    for e in g.edges:
        if e.kind == "CONTAINS":
            continue
        a, b = g.nodes[e.src], g.nodes[e.dst]
        if a.domain_id and b.domain_id and a.domain_id != b.domain_id:
            cross += 1
        net.add_edge(a.id, b.id)
    return {
        "cross_domain": cross,
        "cyclic_components": sum(
            len(s) > 1 for s in nx.strongly_connected_components(net)
        ),
        "dead_ratio": sum(n.is_dead for n in g.nodes.values()) / max(1, len(g.nodes)),
    }


def compare_graphs(before, after):
    from .intel import impact, network

    nets = {True: network(before), False: network(after)}
    changes = []
    domains = {}
    risk_cache = {}
    sources = [
        {p: text.splitlines() for p, text in g.sources.items()} for g in (before, after)
    ]

    def body(node, lines):
        file = lines.get(node.path, [])
        if node.kind == "file":
            return file
        return file[node.start_line - 1 : node.end_line]

    # What a symbol or link says, not where it sits: code that only moved down
    # its file, or gained a caller, has not changed.
    def meaning(kind, item, lines):
        if kind == "node":
            return (
                item.kind,
                item.parent_id,
                item.layer,
                item.is_entry_point,
                body(item, lines),
            )
        return item.resolution, sorted(e.snippet for e in item.evidence)

    for kind, old, new in (
        ("node", before.nodes, after.nodes),
        ("edge", {e.id: e for e in before.edges}, {e.id: e for e in after.edges}),
    ):
        for key in sorted(old.keys() | new.keys()):
            if key not in old:
                status = "added"
            elif key not in new:
                status = "removed"
            elif meaning(kind, old[key], sources[0]) != meaning(
                kind, new[key], sources[1]
            ):
                status = "changed"
            else:
                continue
            removed = status == "removed"
            graph = before if removed else after
            item = old[key] if removed else new[key]
            owner = item if kind == "node" else graph.nodes[item.src]
            domain_node = (
                owner if owner.kind == "domain" else graph.nodes.get(owner.domain_id)
            )
            domain = (
                domain_node.name if domain_node else owner.domain_id or "Unassigned"
            )
            counts = domains.setdefault(
                domain,
                {
                    k: dict.fromkeys(("added", "removed", "changed"), 0)
                    for k in ("node", "edge")
                },
            )
            counts[kind][status] += 1
            cache_key = (removed, owner.id)
            if cache_key not in risk_cache:
                result = impact(graph, [owner.id], nets[removed], recent=False)
                risk_cache[cache_key] = (
                    result.risk,
                    result.level,
                    len(result.affected),
                )
            risk, level, affected = risk_cache[cache_key]
            label = (
                owner.qualname
                if kind == "node"
                else f"{owner.qualname} → {graph.nodes[item.dst].qualname} ({item.kind})"
            )
            changes.append(
                dict(
                    id=key,
                    kind=kind,
                    status=status,
                    domain=domain,
                    label=label,
                    path=owner.path,
                    risk=risk,
                    level=level,
                    affected=affected,
                )
            )
    changes.sort(key=lambda c: (-c["risk"], -c["affected"], c["id"]))
    return {"changes": changes, "domains": domains}

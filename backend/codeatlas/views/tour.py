"""The guided tour: a few places worth seeing first in a project that is new to you."""

from collections import defaultdict

from pydantic import BaseModel

from ..analysis.intel import CALLABLE, STORES
from .gist import own_code

STARTS = {"CALLS", "REFERS_TO", "ROUTES_TO", "EXECUTES", "PERFORMS", "CALLS_PROGRAM"}
KINDS = {
    "endpoint": "an API",
    "cics_txn": "a transaction",
    "jcl_job": "a batch job",
    "program": "a program",
}


class TourStop(BaseModel):
    id: str
    title: str
    note: str


def plural(n, one, many=""):
    return f"{n:,} {one if n == 1 else many or one + 's'}"


def tour(g) -> list[TourStop]:
    """Where work arrives, what it runs, what most code uses, what to be careful with
    and where the data ends up. Each stop is left out when the project has none."""
    stops = []
    seen = set()

    def stop(node, title, note):
        if node and node.id not in seen:
            seen.add(node.id)
            stops.append(TourStop(id=node.id, title=title, note=note))

    def own(n):
        return n.layer != "test"

    leads = defaultdict(list)
    users = defaultdict(set)
    access = defaultdict(set)
    writers = {}
    for e in g.edges:
        a, b = g.nodes[e.src], g.nodes[e.dst]
        if not own(a) or not own(b):
            continue
        if e.kind in STARTS and b.path:
            leads[a.id].append(b)
        if (e.kind in STARTS or e.kind == "COPIES") and b.path and a.id != b.id:
            users[b.id].add((a.path, a.id))
        # Job control names every library it needs, which says little about the data.
        if e.kind in {"READS", "WRITES"} and b.kind in STORES and a.kind != "jcl_step":
            access[b.id].add(a.id)
            if e.kind == "WRITES":
                writers.setdefault(b.id, a)
    for n in g.nodes.values():
        if n.kind == "paragraph" and n.parent_id:
            leads[n.parent_id].append(n)

    def behind(start, depth=4):
        """The code that runs from one place on, nearest first."""
        found, todo = {}, [(start, 0)]
        while todo:
            node, far = todo.pop(0)
            for n in leads.get(node.id, ()):
                if n.id not in found and n.id != start.id and far < depth:
                    found[n.id] = n
                    todo.append((n, far + 1))
        return [n for n in found.values() if n.kind in CALLABLE]

    def files(n):
        return len({path for path, _ in users[n.id]})

    entries = [n for n in own_code(g) if n.is_entry_point]
    order = {"endpoint": 3, "cics_txn": 3, "program": 2}
    first = max(
        entries,
        key=lambda n: (
            order.get(n.kind, 1),
            # What changes data tells more than what shows it.
            n.name.startswith(("POST", "PUT")),
            len(behind(n, 2)),
            n.id,
        ),
        default=None,
    )
    if first:
        steps = behind(first)
        kind = KINDS.get(first.kind, "code that something outside starts")
        note = (
            f"Work arrives in {len(entries):,} places, and this is one of them. It is "
            f"{kind}."
            if len(entries) > 1
            else f"This is where work arrives. It is {kind}."
        )
        if steps:
            note += (
                f" {plural(len(steps), 'piece')} of code can run from here."
                if len(steps) > 1
                else f" It runs {steps[0].name}."
            )
        stop(first, "Start where work arrives", note)
        main = max(
            behind(first, 3),
            key=lambda n: (n.metrics.complexity, n.metrics.fan_out, n.id),
            default=None,
        )
        if main:
            stop(
                main,
                "See what it runs",
                f"Behind that start, {main.name} decides the most, with "
                f"{plural(main.metrics.complexity, 'path')} through it. Open Trace to "
                "follow it step by step.",
            )
    common = [
        n
        for n in g.nodes.values()
        if own(n) and n.path and n.kind in CALLABLE | {"copybook"} and users[n.id]
    ]
    busiest = max(
        common, key=lambda n: (files(n), len(users[n.id]), n.id), default=None
    )
    if busiest and len(users[busiest.id]) > 1:
        many = files(busiest)
        stop(
            busiest,
            "Know what the rest relies on",
            f"{busiest.name} is used in {plural(len(users[busiest.id]), 'place')}"
            + (f" across {many} files" if many > 1 else "")
            + ". A change here is felt further than anywhere else.",
        )
    risky = max(
        (
            n
            for n in common
            if n.id not in seen and n.metrics.complexity > 4 and len(users[n.id]) > 2
        ),
        key=lambda n: (n.metrics.complexity * len(users[n.id]), n.id),
        default=None,
    )
    if risky:
        stop(
            risky,
            "Take care here",
            f"{risky.name} is both complex and in demand: "
            f"{plural(risky.metrics.complexity, 'path')} through it, and "
            f"{plural(len(users[risky.id]), 'place')} that use it. Read its change "
            "report before you edit it.",
        )
    if access:
        store = g.nodes[max(access, key=lambda i: (len(access[i]), i in writers, i))]
        by = writers.get(store.id)
        places = len(access[store.id])
        note = f"{store.name} is read or written in {plural(places, 'place')}."
        if by and places > 1:
            note += f" One of them is {by.name}, which writes it."
        elif by:
            note = f"{by.name} writes its result to {store.name}."
        stop(store, "End where the data is kept", note)
    return stops

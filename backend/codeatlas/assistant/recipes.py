"""Offline answers. Every sentence about the code is built from indexed evidence."""

import re
from collections import defaultdict
from itertools import pairwise

import networkx as nx

from ..analysis.intel import Route, count, network
from ..analysis.report import build
from ..views.architecture import architecture
from ..views.business import business

# Business words people use, and the abbreviations code tends to use for them.
SYNONYMS = {
    "transaction": ["transaction", "transfer", "payment", "txn", "trn", "tran"],
    "customer": ["customer", "cust", "client", "account", "acct"],
    "payment": ["payment", "pay", "payslip", "billing", "bill"],
    "account": ["account", "acct"],
    "user": ["user", "usr", "auth", "login"],
    "card": ["card", "crd"],
    "order": ["order", "checkout", "cart"],
}
STOP = set(
    """the how what does explain show complete from and are this that with flow flows
    workflow execution database data api code into which who when where why""".split()
)


class Writer:
    def __init__(self, g):
        self.g = g
        self.ids = []
        self.lines = []

    def cite(self, identity):
        self.ids.append(identity)
        return f"[[node:{identity}]]"

    def add(self, *lines):
        self.lines.extend(lines)

    def relation(self, edge):
        line = f" (line {edge.evidence[0].line})" if edge.evidence else ""
        kind = edge.kind.lower().replace("_", " ")
        return f"{self.cite(edge.src)} {kind} {self.cite(edge.dst)}{line}."


def mentioned(g, words):
    """The longest symbol name that appears as a whole word in the question."""
    hidden = {"file", "domain", "package", "module", "external_api", "field"}
    found = [
        n
        for n in g.nodes.values()
        if len(n.name) > 2
        and n.name.lower() in words
        and n.kind not in hidden
        and re.search(rf"(?<![\w-]){re.escape(n.name.lower())}(?![\w-])", words)
    ]
    return min(found, key=lambda n: (-len(n.name), n.id), default=None)


def concepts(words):
    """Each meaningful word in the question, with the spellings code may use."""
    result = []
    for word in re.findall(r"[a-z]{3,}", words):
        stem = word.rstrip("s")
        if word not in STOP and stem not in STOP:
            result.append(SYNONYMS.get(stem, [stem]))
    return result


def matches(wanted, text):
    return sum(any(spelling in text for spelling in group) for group in wanted)


def best_entry(g, words, chosen):
    if chosen and chosen.is_entry_point:
        return chosen
    wanted = concepts(words)
    outgoing = defaultdict(list)
    writers = set()
    for e in g.edges:
        if e.kind in {"ROUTES_TO", "EXECUTES", "CALLS", "PERFORMS"}:
            outgoing[e.src].append(e.dst)
        if e.kind == "WRITES":
            writers.add(g.nodes[e.src].path)

    def score(n):
        reached = [g.nodes[i] for i in outgoing.get(n.id, [])]
        # Symbol names say more about purpose than the folders they sit in.
        text = " ".join([n.qualname, *(x.qualname for x in reached)]).lower()
        changes = n.name.startswith(("POST", "PUT")) or any(
            x.path in writers for x in reached
        )
        kind = {"endpoint": 4, "cics_txn": 3, "jcl_job": 1}.get(n.kind, 2)
        return (matches(wanted, text), changes, kind, len(reached), n.id)

    entries = [
        n for n in g.nodes.values() if n.is_entry_point and n.layer != "test" and n.path
    ]
    return max(entries, key=score, default=None)


def workflow(w, words, chosen, trace):
    g = w.g
    trace.extend(["list_entry_points", "get_exec_path"])
    entry = best_entry(g, words, chosen)
    if not entry:
        return
    chart = business(g, entry.id)
    if not chart.stops:
        return
    w.add(f"## Workflow from {w.cite(entry.id)}")
    labels = defaultdict(list)
    for road in chart.roads:
        if road.label in {"yes", "no"}:
            labels[road.dst].append(road.label)
    for i, stop in enumerate(chart.stops[:30], 1):
        where = stop.callees[0] if stop.callees else stop.symbol
        branch = f"if {labels[stop.id][0]}: " if len(labels[stop.id]) == 1 else ""
        w.add(f"{i}. {branch}{stop.label} · {w.cite(where)}")
    if len(chart.stops) > 30:
        w.add(f"- {len(chart.stops) - 30} further steps are in the Flow view.")
    # Direct calls let the reader replay the path on the map.
    seen = {entry.id}
    frontier = [entry.id]
    hops = 0
    while frontier and hops < 12:
        source = frontier.pop(0)
        for e in g.edges:
            target = g.nodes[e.dst]
            if (
                e.src == source
                and e.kind in {"ROUTES_TO", "EXECUTES", "CALLS", "PERFORMS", "WRITES"}
                and target.path + target.kind != "external_api"
                and e.resolution != "unresolved"
                and e.dst not in seen
                and hops < 12
            ):
                seen.add(e.dst)
                frontier.append(e.dst)
                w.add(w.relation(e))
                hops += 1


def change_impact(w, chosen, trace):
    g = w.g
    trace.append("impact")
    if not chosen:
        return
    full = build(g, [chosen.id])
    report = full.impact
    modules = defaultdict(list)
    for a in report.affected:
        node = g.nodes[a.id]
        if node.layer != "test" and node.kind not in {
            "module",
            "file",
            "domain",
            "package",
        }:
            modules[node.path or node.kind].append(a)
    total = sum(map(len, modules.values()))
    w.add(
        f"## Changing {w.cite(chosen.id)}",
        f"**{report.level} risk** ({report.risk}/100). "
        f"{total} upstream {'symbol' if total == 1 else 'symbols'} in "
        f"{len(modules)} module{'s' * (len(modules) != 1)} "
        f"{'depends' if total == 1 else 'depend'} on it.",
    )
    for reason in report.reasons:
        w.add(f"- {reason.text}")
    w.add("**What uses it**" if modules else "")
    for path, found in sorted(modules.items(), key=lambda p: p[1][0].distance)[:12]:
        names = ", ".join(
            f"{w.cite(a.id)} ({a.distance} hop{'s' * (a.distance > 1)})"
            for a in found[:6]
        )
        w.add(f"- **{path}**: {names}")
    entries = [i for i in report.entries if i != chosen.id]
    if entries:
        w.add("Entry points to retest: " + ", ".join(map(w.cite, entries[:8])) + ".")
    if report.tables:
        w.add(
            "Data touched on those paths: "
            + ", ".join(map(w.cite, report.tables[:8]))
            + "."
        )
    if full.rules:
        w.add("**Business rules affected**")
        for rule in full.rules[:6]:
            when = f" when `{rule.when}`" if rule.when else ""
            w.add(f"- {rule.text}{when} · {w.cite(rule.node)}")
    w.add(
        "Tests that reach this code: "
        + (", ".join(map(w.cite, report.tests[:6])) if report.tests else "none found")
        + "."
    )
    missing(w, full)


def missing(w, full):
    wanted = [c for c in full.checks if c.missing]
    if wanted:
        w.add("**Tests to write**")
        for check in wanted[:8]:
            w.add(f"- {check.title}. {check.hint} · {w.cite(check.node)}")


def tests_for(w, chosen, trace):
    trace.append("impact")
    full = build(w.g, [chosen.id])
    tests = full.impact.tests
    w.add(
        f"## Tests for {w.cite(chosen.id)}",
        f"{count(len(tests), 'existing test reaches', 'existing tests reach')} it: "
        + ", ".join(map(w.cite, tests[:8]))
        + "."
        if tests
        else "No test reaches it yet.",
    )
    missing(w, full)
    if not any(c.missing for c in full.checks):
        w.add("Every check worth making is already reached by a test.")


def data_flow(w, words, trace):
    g = w.g
    trace.extend(["list_entry_points", "list_tables", "find_paths"])
    wanted = concepts(words)

    def rank(n):
        return (-matches(wanted, n.qualname.lower()), n.id)

    stores = sorted((n for n in g.nodes.values() if n.kind == "table"), key=rank)
    stores += sorted((n for n in g.nodes.values() if n.kind == "datafile"), key=rank)
    starts = sorted(
        (n for n in g.nodes.values() if n.kind in {"endpoint", "cics_txn"}), key=rank
    )
    found = []
    net = network(g)
    for start in starts[:30]:
        best = None
        reached = nx.single_source_shortest_path(net, start.id)
        for store in stores[:30]:
            if store.id in reached:
                nodes = reached[store.id]
                steps = [net[a][b]["edge"] for a, b in pairwise(nodes)]
                writes = steps[-1].kind == "WRITES"
                if not best or writes:
                    route = Route(nodes=nodes, steps=steps, directed=True)
                    best = (start, store, route)
                if writes:
                    break
        if best:
            found.append(best)
    # Data arriving at an API is most often a question about where it is stored.
    found.sort(key=lambda f: f[2].steps[-1].kind != "WRITES")
    found = found[:3]
    for start, store, route in found:
        if not w.lines:
            w.add(f"## From {w.cite(start.id)} to {w.cite(store.id)}")
            w.add(*(w.relation(e) for e in route.steps))
            first = list(route.nodes)
        else:
            chain = " → ".join(w.cite(i) for i in route.nodes)
            w.add(f"- Also: {chain}")
    return first if found else []


def dependencies(w, chosen, trace):
    g = w.g
    trace.extend(["get_node", "get_neighbors"])
    inside = {chosen.id} | {n.id for n in g.nodes.values() if n.parent_id == chosen.id}
    groups = defaultdict(dict)
    for e in g.edges:
        if e.kind in {"CONTAINS", "CO_CHANGES"}:
            continue
        b = g.nodes[e.dst]
        if e.src in inside and e.dst not in inside:
            if e.kind == "COPIES":
                groups["Copybooks it includes"][e.dst] = e
            elif b.kind in {"table", "datafile", "common_block"}:
                verb = "writes" if e.kind == "WRITES" else "reads"
                groups[f"Data it {verb}"][e.dst] = e
            elif e.kind == "CALLS_PROGRAM":
                groups["Programs it transfers to"][e.dst] = e
            elif e.kind not in {"PERFORMS", "GOTO"}:
                groups["Code it uses"][e.dst] = e
        elif e.dst in inside and e.src not in inside:
            groups["Upstream: what depends on it"][e.src] = e
    where = chosen.path or "an external boundary"
    w.add(
        f"## Dependencies of {w.cite(chosen.id)}",
        f"A {chosen.kind.replace('_', ' ')} at {where}, line {chosen.start_line}.",
    )
    for title, found in groups.items():
        w.add(f"**{title} ({len(found)})**")
        for other, edge in list(found.items())[:12]:
            line = edge.evidence[0].line if edge.evidence else 0
            w.add(f"- {w.cite(other)}" + (f" · line {line}" if line else ""))
        if len(found) > 12:
            w.add(f"- and {len(found) - 12} more in the Dependencies view.")
    if not groups:
        w.add("No relationships to other symbols were found.")


def overview(w, trace):
    g = w.g
    trace.append("get_architecture")
    model = architecture(g)
    languages = {
        "py": "Python",
        "java": "Java",
        "cbl": "COBOL",
        "f": "Fortran",
    }
    used = sorted({languages[n.lang] for n in g.nodes.values() if n.lang in languages})
    w.add(
        f"## {g.name}",
        f"{len(g.sources)} source files in {', '.join(used)}, "
        f"{len(g.nodes)} symbols and {len(g.edges)} relationships.",
    )
    for tier in model.tiers:
        members = [c for c in model.components if c.tier == tier.id]
        names = ", ".join(
            w.cite(c.node_id) if c.node_id else c.label for c in members[:6]
        )
        more = f" and {len(members) - 6} more" if len(members) > 6 else ""
        w.add(f"- **{tier.label}**: {names}{more}")


def related(w, chosen, incoming, trace):
    g = w.g
    trace.extend(["get_node", "get_neighbors"])
    kinds = {"CONTAINS", "CO_CHANGES", "IMPORTS"}
    edges = [
        e
        for e in g.edges
        if e.kind not in kinds and (e.dst if incoming else e.src) == chosen.id
    ]
    title = "What uses" if incoming else "What is used by"
    w.add(f"## {title} {w.cite(chosen.id)}")
    w.add(*(w.relation(e) for e in edges[:20]))
    if not edges:
        w.add("No direct references were found in the indexed code.")


STORES = {"table", "datafile", "common_block"}
CALLABLE = {"function", "method", "paragraph", "program"}


def store_users(g, store_id):
    """Who writes and who reads one data store, with the line that does it."""
    writers, readers = {}, {}
    for e in g.edges:
        if e.dst == store_id and e.kind in {"WRITES", "READS"}:
            (writers if e.kind == "WRITES" else readers)[e.src] = e
    return writers, readers


def data_access(w, chosen, trace):
    trace.extend(["get_node", "get_neighbors"])
    writers, readers = store_users(w.g, chosen.id)
    w.add(f"## Who uses {w.cite(chosen.id)}")
    for title, found in (("Written by", writers), ("Read by", readers)):
        if not found:
            continue
        w.add(f"**{title} ({len(found)})**")
        for source, edge in list(found.items())[:12]:
            line = f" · line {edge.evidence[0].line}" if edge.evidence else ""
            w.add(f"- {w.cite(source)}{line}")
    if not writers and not readers:
        w.add("No indexed code reads or writes it.")


def stores_list(w, trace):
    g = w.g
    trace.append("list_tables")
    found = []
    for n in g.nodes.values():
        if n.kind in STORES:
            writers, readers = store_users(g, n.id)
            if writers or readers:
                found.append((n, writers, readers))
    if not found:
        return
    found.sort(key=lambda f: (-len(f[1]) - len(f[2]), f[0].name))
    w.add(f"## Data stores ({len(found)})")
    for n, writers, readers in found[:15]:
        parts = []
        if writers:
            parts.append("written by " + ", ".join(map(w.cite, list(writers)[:3])))
        if readers:
            parts.append("read by " + ", ".join(map(w.cite, list(readers)[:3])))
        w.add(f"- {w.cite(n.id)}: {'; '.join(parts)}")


def entry_list(w, trace):
    g = w.g
    trace.append("list_entry_points")
    entries = sorted(
        (n for n in g.nodes.values() if n.is_entry_point and n.layer != "test"),
        key=lambda n: (n.kind != "endpoint", n.path, n.start_line),
    )
    if not entries:
        return
    w.add(f"## Entry points ({len(entries)})")
    for n in entries[:20]:
        w.add(f"- {w.cite(n.id)} · {n.path or n.kind.replace('_', ' ')}")
    if len(entries) > 20:
        w.add(f"- and {len(entries) - 20} more under Landmarks.")


def risky(w, trace):
    g = w.g
    trace.append("rank_symbols")

    def score(n):
        return (1 + n.metrics.complexity) * (1 + n.metrics.fan_in)

    found = sorted(
        (
            n
            for n in g.nodes.values()
            if n.kind in CALLABLE and n.layer != "test" and score(n) > 2
        ),
        key=lambda n: (-score(n), n.id),
    )[:8]
    if not found:
        return
    w.add(
        "## Change these with care",
        "Ranked by decision complexity and by how much other code depends on them.",
    )
    for i, n in enumerate(found, 1):
        tested = "tested" if n.metrics.test_refs else "no test found"
        w.add(
            f"{i}. {w.cite(n.id)}: complexity {n.metrics.complexity}, "
            f"used by {n.metrics.fan_in}, {tested}."
        )


def unused(w, trace):
    g = w.g
    trace.append("find_unused")
    found = sorted(
        (n for n in g.nodes.values() if n.is_dead and n.kind in CALLABLE),
        key=lambda n: (n.path, n.start_line),
    )
    if not found:
        # Citing what was checked keeps the answer verifiable.
        start = next((n for n in g.nodes.values() if n.is_entry_point), None)
        if start:
            w.add(
                "## No unused code found",
                f"Every function is reachable from {w.cite(start.id)} "
                "or another entry point.",
            )
        return
    w.add(
        f"## Possibly unused code ({len(found)})",
        "No indexed reference reaches these. Dynamic calls can still use them.",
    )
    for n in found[:15]:
        w.add(f"- {w.cite(n.id)} · {n.path}:{n.start_line}")


def cycles(w, trace):
    g = w.g
    trace.append("find_cycles")
    net = nx.DiGraph(
        (e.src, e.dst)
        for e in g.edges
        if e.kind in {"CALLS", "IMPORTS", "CALLS_PROGRAM", "PERFORMS"}
    )
    groups = [sorted(c) for c in nx.strongly_connected_components(net) if len(c) > 1]
    groups.sort(key=lambda c: (-len(c), c))
    if not groups:
        # Citing what was checked keeps the answer verifiable.
        start = next((n for n in g.nodes.values() if n.is_entry_point), None)
        if start:
            w.add(
                "## No circular dependencies",
                f"Calls and imports reachable from {w.cite(start.id)} "
                "and everywhere else form no cycle.",
            )
        return
    w.add(f"## Circular dependencies ({len(groups)})")
    for group in groups[:6]:
        w.add("- " + " ↔ ".join(w.cite(i) for i in group[:5]))


def rules(w, words, chosen, trace):
    """The checks that can refuse a request, read from the business process."""
    g = w.g
    trace.extend(["list_entry_points", "get_exec_path"])
    starts = [chosen] if chosen and chosen.kind in CALLABLE | {"endpoint"} else []
    if not starts:
        entry = best_entry(g, words, chosen)
        starts = [entry] if entry else []
    for start in starts:
        chart = business(g, start.id)
        stops = {s.id: s for s in chart.stops}
        before = defaultdict(list)
        for road in chart.roads:
            before[road.dst].append((road.src, road.label))

        def condition(at):
            """The nearest decision leading here, and which way it went."""
            seen = set()
            while at not in seen and before[at]:
                seen.add(at)
                source, label = before[at][0]
                decides = " / " not in label
                if decides and source in stops and stops[source].kind == "decision":
                    return stops[source], label
                at = source
            return None

        found = [(s, condition(s.id)) for s in chart.stops if s.kind == "reject"]
        if not found:
            continue
        w.add(f"## Rules checked from {w.cite(start.id)}")
        for i, (stop, why) in enumerate(found, 1):
            when = ""
            if why:
                negated = "not " if why[1] == "no" else ""
                when = f" when {negated}“{why[0].label.rstrip('?')}”"
            w.add(f"{i}. {stop.label}{when} · {w.cite(stop.symbol)}")


def explain(w, chosen, trace):
    g = w.g
    trace.extend(["get_node", "get_exec_path", "get_neighbors"])
    where = chosen.path or "an external boundary"
    w.add(
        f"## {w.cite(chosen.id)}",
        f"A {chosen.kind.replace('_', ' ')} in {where}, line {chosen.start_line}. "
        f"Complexity {chosen.metrics.complexity}, used by {chosen.metrics.fan_in}, "
        f"uses {chosen.metrics.fan_out}.",
    )
    chart = business(g, chosen.id)
    steps = [s for s in chart.stops if s.kind not in {"start", "end"}]
    if steps:
        w.add("**What it does**")
        for i, stop in enumerate(steps[:10], 1):
            w.add(f"{i}. {stop.label}")
        if len(steps) > 10:
            w.add(f"- {len(steps) - 10} further steps are in the Flow view.")
    callers = [
        e
        for e in g.edges
        if e.dst == chosen.id and e.kind not in {"CONTAINS", "CO_CHANGES", "IMPORTS"}
    ]
    if callers:
        w.add("**Called from** " + ", ".join(w.cite(e.src) for e in callers[:8]) + ".")


def answer(g, question, selection):
    """Return (lines, cited ids, highlighted path, tool trace)."""
    words = question.partition("\nView context: ")[0].lower()
    chosen = mentioned(g, words) or g.nodes.get(selection)
    w = Writer(g)
    trace = ["search_symbols"]
    route = []

    def has(*patterns):
        return any(re.search(p, words) for p in patterns)

    named = mentioned(g, words)
    if (
        chosen
        and chosen.kind in STORES
        and has(r"\b(writes?|reads?|updates?|uses?|touch|access)", r"stored")
        and not has(r"\bimpact", r"affect", r"\bbreak")
    ):
        data_access(w, chosen, trace)
    elif not named and has(
        r"\brisk", r"careful", r"most complex", r"hot ?spot", r"refactor first"
    ):
        risky(w, trace)
    elif has(r"dead code", r"unused", r"never (called|used)"):
        unused(w, trace)
    elif has(r"circular", r"\bcycles?\b", r"cyclic"):
        cycles(w, trace)
    elif has(r"business rules?", r"\brules?\b", r"reject", r"declin", r"validation"):
        rules(w, words, named, trace)
    elif chosen and has(r"\btests?\b", r"\btested\b", r"\buntested\b"):
        tests_for(w, chosen, trace)
    elif has(r"\bimpact", r"affect", r"\bchang", r"\bbreak"):
        change_impact(w, chosen, trace)
    elif has(r"entry ?points?") or has(
        r"(list|what|which)( are)?( all)?( the)? (apis?|endpoints|routes|jobs)\b"
    ):
        entry_list(w, trace)
    elif has(
        r"(list|what|which)( are)?( all)?( the)?( database)? "
        r"(tables|data ?stores|datasets)\b"
    ):
        stores_list(w, trace)
    elif has(r"database", r"\breach", r"directions", r"data flow", r"data flowing"):
        route = data_flow(w, words, trace)
    elif has(
        r"workflow", r"execution", r"transaction flow", r"process\b", r"what happens"
    ):
        workflow(w, words, chosen, trace)
    elif (
        has(r"who (calls|uses)", r"where is .* used", r"callers", r"upstream")
        and chosen
    ):
        related(w, chosen, True, trace)
    elif has(r"what does .* (call|use)", r"callees", r"downstream") and chosen:
        related(w, chosen, False, trace)
    elif has(
        r"overview",
        r"architecture",
        r"summar",
        r"what (does|is) (this|the) (project|app|application|system|repo|code)",
    ):
        overview(w, trace)
    elif has(r"explain", r"describe", r"what does .* do", r"how does .* work") and (
        chosen and chosen.kind in CALLABLE | {"endpoint", "cics_txn", "jcl_job"}
    ):
        explain(w, chosen, trace)
    elif chosen:
        dependencies(w, chosen, trace)
    return w.lines, w.ids, route, trace

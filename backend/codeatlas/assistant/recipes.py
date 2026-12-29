"""Offline answers. Every sentence about the code is built from indexed evidence."""

import re
from collections import defaultdict
from itertools import pairwise

import networkx as nx

from ..analysis.intel import Route, contents, count, network
from ..analysis.report import build
from ..analysis.rules import rules_in
from ..indexing.coverage import unread
from ..indexing.webtests import is_test
from ..views.architecture import architecture
from ..views.business import business
from .topics import about as ordinary
from .topics import facts, gist, subject, wish

# Business words people use, and the abbreviations code tends to use for them.
SYNONYMS = {
    "transaction": ["transaction", "transfer", "payment", "txn", "trn", "tran"],
    "customer": ["customer", "cust", "client", "account", "acct"],
    "payment": ["payment", "pay", "payslip", "billing", "bill"],
    "account": ["account", "acct"],
    "user": ["user", "usr", "auth", "login"],
    "card": ["card", "crd"],
    "order": ["order", "checkout", "cart"],
    "authentication": ["auth", "authenticate", "login", "signin", "password"],
    "authorization": ["auth", "authorize", "permission", "role", "access"],
    "permission": ["permission", "role", "access"],
    "login": ["login", "signin", "auth"],
    "error": ["error", "exception", "fail", "failed", "failure", "abend"],
    "email": ["email", "mail", "smtp"],
}
STOP = set(
    """the how what does explain show complete from and are this that with flow flows
    workflow execution database data api code into which who when where why
    done hello can you your does there have has please about tell walk through""".split()
)
# Words people ask with. "What breaks if I change this?" is not about a class that
# happens to be called Change.
EVERYDAY = set(
    """all any app application apis architecture break breaks broken business call
    called caller callers calls change changed changes changing check checks circular
    class classes cycle cycles dead depend dependencies dependency depends describe
    endpoint endpoints entries entry every execution file files find function
    functions get give handle handled handles happen happens impact impacts it its
    job jobs list method methods missing module modules overview path paths point
    points process project reach reaches read reads reject rejected repo repository
    request requests risk riskiest risks risky route routes rule rules selection
    start store stored stores summary system table tables test tested tests that
    this unused update updates use used uses using validation write writes""".split()
)
PICK = "Select a symbol first, on the map or through search, then ask again."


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


def mentioned(g, question):
    """The longest symbol name that appears as a whole word in the question."""
    words = question.lower()
    hidden = {"file", "domain", "package", "module", "external_api", "field"}

    def said(name):
        exact = re.escape(name)
        if name not in EVERYDAY | STOP | {"error", "errors"}:
            return re.search(rf"(?<![\w-]){exact}(?![\w-])", words)
        # An everyday word is a name when it is written or placed like one.
        return re.search(
            rf"`{exact}`|\b{exact}\(|"
            rf"\b(function|method|class|calls?|uses?|change|changing)\s+{exact}\W*$",
            words,
        )

    found = [
        n
        for n in g.nodes.values()
        if len(n.name) > 2
        and n.name.lower() in words
        and n.kind not in hidden
        and said(n.name.lower())
    ]
    return min(
        found,
        key=lambda n: (-len(n.name), n.name not in question, n.layer == "test", n.id),
        default=None,
    )


def concepts(words):
    """Each meaningful word in the question, with the spellings code may use."""
    result = []
    for word in re.findall(r"[a-z]{3,}", words):
        stem = word.rstrip("s")
        if not {word, stem} & (STOP | EVERYDAY):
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
        if e.kind in {"ROUTES_TO", "EXECUTES", "CALLS", "REFERS_TO", "PERFORMS"}:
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
        w.add(
            "No API, job or other entry point was found, so there is no workflow to "
            "follow. Select a function and open Trace to see its steps."
        )
        return
    chart = business(g, entry.id)
    if not chart.stops:
        w.add(f"No steps could be read from {w.cite(entry.id)}.")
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
                and e.kind
                in {"ROUTES_TO", "EXECUTES", "CALLS", "REFERS_TO", "PERFORMS", "WRITES"}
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
        w.add(PICK)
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
        f"**{report.level} risk.** "
        f"{total} upstream {'symbol' if total == 1 else 'symbols'} in "
        f"{len(modules)} module{'s' * (len(modules) != 1)} "
        f"{'depends' if total == 1 else 'depend'} on it.",
    )
    for a in report.answers:
        w.add(f"- **{a.asks}** {a.says}. {a.why}.")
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


def untested(w, trace):
    """Code that no test leads to, with the riskiest first."""
    g = w.g
    trace.append("impact")
    tests = [n.id for n in g.nodes.values() if is_test(n)]
    net = network(g)
    reached = (
        nx.multi_source_dijkstra_path_length(net, tests, weight=None) if tests else {}
    )
    code = [
        n for n in g.nodes.values() if n.kind in CALLABLE - {"program"} and not_test(n)
    ]
    left = sorted(
        (n for n in code if n.id not in reached), key=lambda n: (-weight(n), n.id)
    )
    if not code:
        w.add("No functions were found in this project.")
        return
    if len(left) == len(code):
        tests = []
    if not left:
        w.add(
            "## Every function is reached by a test",
            f"All {len(code)} are. For what those tests may not check, ask which "
            "tests are missing for a function by name.",
        )
        return
    w.add(
        f"## {len(left)} of {len(code)} functions are not reached by a test"
        if tests
        else "## No test was found that reaches this code",
        "Start with these. They are the most complex and the most used.",
    )
    for i, n in enumerate(left[:10], 1):
        w.add(
            f"{i}. {w.cite(n.id)}: complexity {n.metrics.complexity}, "
            f"used by {n.metrics.fan_in}."
        )
    w.add(f"Ask “Which tests are missing for {left[0].name}?” to see what to write.")


def data_flow(w, words, trace):
    g = w.g
    trace.extend(["list_entry_points", "list_tables", "find_paths"])
    wanted = concepts(words)

    def rank(n):
        return (-matches(wanted, n.qualname.lower()), n.id)

    stores = sorted((n for n in g.nodes.values() if n.kind == "table"), key=rank)
    stores += sorted((n for n in g.nodes.values() if n.kind == "datafile"), key=rank)
    starts = sorted(
        (
            n
            for n in g.nodes.values()
            if n.kind in {"endpoint", "cics_txn"} and not_test(n)
        ),
        key=rank,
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
    if not found:
        lacking = [
            name
            for name, some in (("API", starts), ("table or data file", stores))
            if not some
        ]
        w.add(
            f"No {' and no '.join(lacking)} was found in this project."
            if lacking
            else "No API was found to lead to a table or data file. The step between "
            "them may be decided while the program runs."
        )
    return first if found else []


UNKNOWN = "Transfers to a program chosen while it runs"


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
                known = "~dynamic:" not in e.dst and "(a variable)" not in b.name
                title = "Programs it transfers to" if known else UNKNOWN
                groups[title][e.dst] = e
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
            # The call names a variable, and this line puts the program's name in it.
            named = edge.kind == "CALLS_PROGRAM" and len(edge.evidence) > 1
            how = f", named on line {edge.evidence[1].line}" if named else ""
            w.add(f"- {w.cite(other)}" + (f" · line {line}{how}" if line else ""))
        if len(found) > 12:
            w.add(f"- and {len(found) - 12} more in the Dependencies view.")
    if not groups:
        w.add("No relationships to other symbols were found.")


def overview(w, trace):
    from ..views.gist import project

    g = w.g
    trace.extend(["get_gist", "get_architecture"])
    model = architecture(g)
    about = project(g)
    w.add(f"## {g.name}", about.about, about.shape)
    if about.source:
        w.lines[-2] += f" (from {about.source})"
    if g.skipped:
        w.add(f"Not read, because the language is not supported: {unread(g.skipped)}.")
    if about.ideas:
        w.add("**The main ideas**")
        for idea in about.ideas:
            w.add(f"- **{idea.name}**: {idea.text} {w.cite(idea.id)}")
    if about.does:
        w.add("**What it does**")
        for a in about.does:
            w.add(f"- **{a.title}**: {a.text} {w.cite(a.id)}")
    w.add("**How it is built**")
    for tier in model.tiers:
        if tier.id == "entry":
            starts = [n for n in g.nodes.values() if n.is_entry_point and not_test(n)]
            starts.sort(key=lambda n: (n.kind != "endpoint", n.path, n.start_line))
            names = ", ".join(w.cite(n.id) for n in starts[:6])
            more = f" and {len(starts) - 6} more" if len(starts) > 6 else ""
            w.add(f"- **{tier.label}**: {names}{more}")
            continue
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
ENTRIES = {"endpoint", "cics_txn", "jcl_job"}
CALLABLE = {"function", "method", "paragraph", "program"}


def not_test(n):
    return n.layer != "test"


def weight(n):
    """How much care a change needs: how complex it is and how much uses it."""
    return (1 + n.metrics.complexity) * (1 + n.metrics.fan_in)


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


def stores_list(w, trace, writes=False):
    g = w.g
    trace.append("list_tables")
    found = []
    for n in g.nodes.values():
        if n.kind in STORES:
            writers, readers = (
                [i for i in users if not_test(g.nodes[i])]
                for users in store_users(g, n.id)
            )
            if writers or readers and not writes:
                found.append((n, writers, readers))
    if not found:
        verb = "writes" if writes else "reads or writes"
        w.add(f"No code that {verb} a table or data file was found.")
        return
    found.sort(key=lambda f: (-len(f[1]) - len(f[2]), f[0].name))
    w.add(f"## Data stores ({len(found)})")
    for n, writers, readers in found[:15]:
        parts = []
        for verb, users in (("written", writers), ("read", readers)):
            if users and not (writes and verb == "read"):
                more = f" and {len(users) - 3} more" if len(users) > 3 else ""
                parts.append(f"{verb} by {', '.join(map(w.cite, users[:3]))}{more}")
        w.add(f"- {w.cite(n.id)}: {'; '.join(parts)}")
    if len(found) > 15:
        w.add(f"- and {len(found) - 15} more.")


def entry_list(w, trace):
    g = w.g
    trace.append("list_entry_points")
    entries = sorted(
        (n for n in g.nodes.values() if n.is_entry_point and n.layer != "test"),
        key=lambda n: (n.kind != "endpoint", n.path, n.start_line),
    )
    if not entries:
        w.add(
            "No API, scheduled job or command was found. This may be a library that "
            "other programs call."
        )
        return
    w.add(f"## Entry points ({len(entries)})")
    for n in entries[:20]:
        w.add(f"- {w.cite(n.id)} · {n.path or n.kind.replace('_', ' ')}")
    if len(entries) > 20:
        w.add(f"- and {len(entries) - 20} more under Landmarks.")


def risky(w, trace):
    g = w.g
    trace.append("rank_symbols")
    found = sorted(
        (
            n
            for n in g.nodes.values()
            if n.kind in CALLABLE
            and not_test(n)
            # Used in one place, a function is risky for that place only.
            and n.metrics.fan_in > 1
            and n.metrics.complexity > 2
        ),
        key=lambda n: (-weight(n), n.id),
    )[:8]
    if not found:
        w.add("Nothing stands out: no complex function is used in more than one place.")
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
        else:
            w.add(
                "Unused code is code that no entry point leads to. No API, job or "
                "command was found here, so CodeAtlas cannot tell what is unused."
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
        if e.kind in {"CALLS", "REFERS_TO", "IMPORTS", "CALLS_PROGRAM", "PERFORMS"}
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
        else:
            w.add("No circular dependencies were found.")
        return
    w.add(f"## Circular dependencies ({len(groups)})")
    for group in groups[:6]:
        w.add("- " + " ↔ ".join(w.cite(i) for i in group[:5]))


def rules(w, words, chosen, trace):
    """The checks that can refuse a request, along its way and then elsewhere."""
    g = w.g
    trace.extend(["list_entry_points", "get_exec_path"])
    within = None
    if chosen:
        within = contents(g, [chosen.id], network(g))
        start = chosen if chosen.kind in CALLABLE | ENTRIES else None
    else:
        start = best_entry(g, words, None)
    told = rules_from(w, start) if start else set()
    if told and chosen:
        return
    found = []
    for n in g.nodes.values():
        if (
            n.kind in CALLABLE
            and not_test(n)
            and n.id not in told
            and (within is None or n.id in within)
        ):
            found.extend((n, rule) for rule in rules_in(g, n))
    wanted = concepts(words)
    found.sort(
        key=lambda f: (
            -matches(wanted, f[0].qualname.lower()),
            -f[0].metrics.fan_in,
            f[0].path,
            f[1].line,
        )
    )
    # A program and its paragraph can both hold the same line.
    found = list({(n.path, r.line, r.text): (n, r) for n, r in found}.values())
    if found:
        where = f" in {w.cite(chosen.id)}" if chosen else ""
        w.add("**Also checked elsewhere**" if told else f"## Business rules{where}")
        shown = 8 if told else 12
        for i, (n, rule) in enumerate(found[:shown], 1):
            when = f" when `{rule.when}`" if rule.when else ""
            w.add(f"{i}. {rule.text}{when} · {w.cite(n.id)}")
        if len(found) > shown:
            w.add(f"- and {len(found) - shown} more. Name a function to see its rules.")
    elif not told:
        where = f"{w.cite(chosen.id)}" if chosen else "this project"
        w.add(
            f"No check that refuses a request was found in {where}. Rules kept in "
            "settings, a database or a library do not show in the code."
        )


def rules_from(w, start):
    """The refusals met on the way from one start; returns the code they are in."""
    chart = business(w.g, start.id)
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
    if found:
        w.add(f"## Rules checked from {w.cite(start.id)}")
    for i, (stop, why) in enumerate(found, 1):
        when = ""
        if why:
            negated = "not " if why[1] == "no" else ""
            when = f" when {negated}“{why[0].label.rstrip('?')}”"
        w.add(f"{i}. {stop.label}{when} · {w.cite(stop.symbol)}")
    return {stop.symbol for stop, _ in found}


def search(w, words, trace):
    """Code whose names match what the question is about."""
    g = w.g
    trace.append("search_symbols")
    wanted = concepts(words)
    found = []
    for n in g.nodes.values():
        if n.kind in CALLABLE | STORES | ENTRIES | {"class"} and not_test(n):
            score = 2 * named_like(wanted, n.name) + named_like(wanted, n.path)
            if score:
                found.append((score, n))
    if not found:
        busiest = max(
            (n for n in g.nodes.values() if n.kind in CALLABLE and not_test(n)),
            key=lambda n: (weight(n), n.id),
            default=None,
        )
        w.add(
            "Nothing in this code matches that question. Answers here come from the "
            "code itself. You can ask:",
            "- What does this project do?",
            "- What are the business rules?",
            "- How does data flow from API to database?",
            "- Which tests are missing?",
        )
        if busiest:
            w.add(f"- What breaks if I change `{busiest.name}`?")
        return
    found.sort(key=lambda f: (-f[0], -f[1].metrics.fan_in, f[1].id))
    trace.append("match_names")
    w.add("## Code with a name like that")
    for _, n in found[:10]:
        at = f" · {n.path}:{n.start_line}" if n.path else ""
        w.add(f"- {w.cite(n.id)}{at}")
    if len(found) > 10:
        w.add(f"- and {len(found) - 10} more. Use the search box to see them.")
    w.add(
        "This is a search by name, not an answer. Ask about one of them to see what it "
        "does."
    )


def named_like(wanted, text):
    """How many of the wanted words are words in a name such as checkLogin."""
    parts = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])", text)
    words = {p.lower().rstrip("s") for p in parts}
    return sum(any(s.rstrip("s") in words for s in group) for group in wanted)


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
    for line, text in gist(g, chosen) if not steps else ():
        w.add(f"- `{text.replace(chr(96), '')[:140]}` · line {line}")
    callers = [
        e
        for e in g.edges
        if e.dst == chosen.id and e.kind not in {"CONTAINS", "CO_CHANGES", "IMPORTS"}
    ]
    if callers:
        w.add("**Called from** " + ", ".join(w.cite(e.src) for e in callers[:8]) + ".")


def answer(g, question, selection):
    """Return (lines, cited ids, highlighted path, tool trace)."""
    question = question.partition("\nView context: ")[0]
    words = question.lower()
    named = mentioned(g, question)
    chosen = named or g.nodes.get(selection)
    w = Writer(g)
    trace = ["search_symbols"]
    route = []

    def has(*patterns):
        return any(re.search(p, words) for p in patterns)

    # "How is the balance stored?" may be about more than a method called balance.
    everyday = (
        named
        and re.fullmatch(r"[a-z]+|[A-Z]+", named.name)
        and not re.search(rf"`{named.name}`|\b{re.escape(named.name)}\(", question)
        and has(
            r"^\W*(how|where|who|why|does|do|is|are|can|what('s| is| are| happens))\b"
        )
        and (
            bool(wish(words))
            or has(r"^\W*what('s| is| are)\b")
            or len(subject(words, EVERYDAY | STOP, SYNONYMS)) > 1
        )
        and not has(r"\bwho (calls|uses)\b|\bcall|\buse[sd]?\b|depend")
        and not has(r"business rules?|\brules?\b|declin|validation")
    )

    def direct():
        """Whether the code itself answers the question, for what nobody has named."""
        return (not named or everyday) and ordinary(
            w, words, EVERYDAY | STOP, SYNONYMS, trace
        )

    refers = has(r"\b(this|it|its|that|selection|selected)\b")
    # "How does it work out the fee?" is about the fee, whatever is selected.
    other = not named and subject(words, EVERYDAY | STOP, SYNONYMS)
    told = False if named else facts(w, words, trace)
    if told is None:
        entry_list(w, trace)
    elif told or everyday and direct():
        pass
    elif everyday and len(subject(words, EVERYDAY | STOP, SYNONYMS)) > 1:
        # One word of it is also the name of some code, which says nothing about the rest.
        search(w, words, trace)
    elif (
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
        about = re.search(
            r"\b(this|selected|selection)\b(?! (project|app|code))", words
        )
        rules(w, words, named or (chosen if about else None), trace)
    elif has(r"\btests?\b", r"\btested\b", r"\buntested\b"):
        if chosen:
            tests_for(w, chosen, trace)
        elif has(r"\b(this|selection)\b(?! (project|app|code))"):
            w.add(PICK)
        else:
            untested(w, trace)
    elif has(r"\b(how|where|who)\b.*\b(chang|affect)ed\b") and direct():
        pass
    elif has(r"\bimpact", r"affect", r"\bchang", r"\bbreak"):
        change_impact(w, chosen, trace)
    elif has(r"entry ?points?") or has(
        r"(list|what|which)( are)?( all)?( the)? (apis?|endpoints|routes|jobs)\b"
    ):
        entry_list(w, trace)
    elif has(
        r"(list|what|which)( are)?( all)?( the)?( database)? "
        r"(tables|data ?stores|datasets)\b",
        r"\b(what|which|who|list)\b.*\b(writes?|reads?|saves?|stores?)\b",
    ):
        stores_list(w, trace, writes=not has(r"\breads?\b", r"tables", r"stores"))
    elif has(r"\b(where|how) (is|are)\b", r"what happens") and direct():
        pass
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
        r"\bgist\b",
        r"main (concepts?|ideas?)",
        r"(explain|describe|about) (this|the) (project|app|application|system|repo|code)",
    ):
        overview(w, trace)
    elif has(
        r"explain", r"describe", r"what does .* do", r"how (do|does|is|are|can)\b"
    ) and ((named or refers) and chosen and chosen.kind in CALLABLE | ENTRIES):
        explain(w, chosen, trace)
    elif named or (chosen and (refers and not other or has(r"depend", r"\bconnect"))):
        dependencies(w, chosen, trace)
    elif direct():
        pass
    elif refers or has(r"depend", r"who (calls|uses)", r"callers", r"callees"):
        w.add(PICK)
    else:
        search(w, words, trace)
    return w.lines, w.ids, route, trace

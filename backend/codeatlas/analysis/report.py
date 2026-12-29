"""The change report: what breaks, which rules and tests matter, and a verdict.

It puts the impact analysis, the business rules and the test links together for one
change, whether that is a picked function, a pasted diff or two Git revisions.
"""

import re
from collections import defaultdict, deque
from itertools import pairwise

from pydantic import BaseModel, Field

from ..indexing.coverage import gap
from ..indexing.engine import implicit
from ..indexing.webtests import is_test
from .basis import Basis, basis
from .contract import Promise
from .intel import (
    CALLABLE,
    STORES,
    STRUCTURE,
    Impact,
    Reason,
    beyond,
    contents,
    count,
    impact,
    is_entry,
    network,
    some,
    to_data,
)
from .risk import answer, grade
from .rules import Rule, boundary, rules_in
from .selection import choose

SHOWN = 12
FAILS = "Other code still uses what is gone, so it fails when it runs"
HIDDEN = {"module", "file", "package", "domain"}
VERBS = {
    "CALLS": "calls",
    "CALLS_PROGRAM": "calls",
    "ROUTES_TO": "handled by",
    "PERFORMS": "performs",
    "EXECUTES": "runs",
    "GOTO": "goes to",
    "INSTANTIATES": "creates",
    "HTTP_CALLS": "requests",
    "WRITES": "writes",
    "READS": "reads",
    "COPIES": "copies",
    "INHERITS": "extends",
    "IMPORTS": "imports",
    "REFERS_TO": "relies on",
}


class Step(BaseModel):
    id: str
    name: str
    kind: str
    path: str = ""
    line: int = 1
    # How the step before leads here.
    verb: str = ""
    changed: bool = False


class Trail(BaseModel):
    """One way the change is felt: from where work enters, down to stored data."""

    steps: list[Step]
    # Data written or read on the way. When the change itself does not lead there,
    # `branch` names the caller that does.
    data: list[Step] = Field(default_factory=list)
    branch: str = ""
    entry: bool = True
    sure: bool = True


class Check(BaseModel):
    kind: str  # rule, entry, caller or unit
    title: str
    hint: str = ""
    missing: bool
    # Why a test that runs this code may still not check it.
    doubt: str = ""
    # Tests that already run this code, by name.
    tests: list[str] = Field(default_factory=list)
    node: str
    path: str = ""
    line: int = 1


class Stop(BaseModel):
    """A call on the way that leads somewhere this project's source does not show."""

    id: str
    by: str
    name: str
    path: str
    line: int
    known: bool  # it is a library's; otherwise nothing says what it is


class Design(BaseModel):
    """What Guardian compares between two revisions."""

    violations: list[str] = Field(default_factory=list)
    crossings: list[str] = Field(default_factory=list)
    cycles: list[str] = Field(default_factory=list)
    # Links that break a rule and were there before this change.
    known: int = 0
    # What callers of the API and readers of the stored data will notice.
    api: list[Promise] = Field(default_factory=list)
    data: list[Promise] = Field(default_factory=list)
    # Who may do something, what is refused and how errors are handled.
    guards: list[Promise] = Field(default_factory=list)


class Report(BaseModel):
    subject: str
    changed: list[Step]
    advice: str
    impact: Impact
    basis: Basis
    trails: list[Trail]
    trail_count: int
    rules: list[Rule]
    rule_count: int
    checks: list[Check]
    check_count: int
    missing: int
    # Checks that a test runs without seeming to look at the outcome.
    unsure: int = 0
    # Existing tests to run again, those most likely to notice the change first.
    tests: list[Step]
    test_count: int
    # Where the analysis ends: what lies past these is not in the report.
    stops: list[Stop] = Field(default_factory=list)
    stop_count: int = 0
    notes: list[str]
    design: Design | None = None
    markdown: str = ""


def step(g, key, net=None, before="", changed=False):
    n = g.nodes[key]
    verb = ""
    if before and net is not None:
        edge = net.get_edge_data(before, key)
        verb = VERBS.get(edge["edge"].kind, "uses") if edge else "uses"
    return Step(
        id=key,
        name=n.name,
        kind=n.kind,
        path=n.path,
        line=n.start_line,
        verb=verb,
        changed=changed,
    )


def chain(g, net, path, changed=()):
    """Steps for a path, without the files and folders it passes through."""
    shown = [
        i
        for i in path
        if g.nodes[i].kind not in HIDDEN or i in changed or is_entry(g.nodes[i])
    ]
    if not shown:
        return []
    # Creating an object and running its constructor are one step to a reader.
    shown = [
        i
        for i, after in zip(shown, [*shown[1:], ""], strict=True)
        if not (after and g.nodes[after].parent_id == i and g.nodes[i].kind == "class")
    ]
    result = [step(g, i, changed=i in changed) for i in shown[:1]]
    for a, b in pairwise(shown):
        result.append(step(g, b, net, a, b in changed))
    return result


def tested_by(g, net):
    """Up to three tests that reach each piece of code, nearest first."""
    found = defaultdict(list)
    queue = deque()
    for n in g.nodes.values():
        if is_test(n):
            queue.append((n.id, n.id))
    while queue:
        at, test = queue.popleft()
        for to in net.successors(at):
            if net[at][to]["edge"].kind in STRUCTURE or test in found[to]:
                continue
            # A helper is passed on the way to the code, and may be listed too.
            if len(found[to]) < 3:
                found[to].append(test)
                queue.append((to, test))
    return found


def trails(g, net, result, changed):
    paths = {a.id: a for a in result.affected}
    entries = [g.nodes[i] for i in result.entries]
    entries.sort(
        key=lambda n: (
            n.kind != "endpoint",
            paths[n.id].distance if n.id in paths else 0,
            n.name,
        )
    )
    starts = [n.id for n in entries]
    entering = set(starts)
    if not starts:
        # Nothing enters here, so begin with the code farthest from the change.
        users = [
            a
            for a in result.affected
            if g.nodes[a.id].layer != "test" and g.nodes[a.id].kind in CALLABLE
        ]
        starts = [a.id for a in sorted(users, key=lambda a: -a.distance)[:3]]
        starts = starts or [i for i in result.changed if g.nodes[i].kind not in HIDDEN]
    found = []
    for start in starts[:SHOWN]:
        path = paths[start].path if start in paths else [start]
        data, branch = [], ""
        for at in reversed(path):
            if g.nodes[at].kind in STORES:
                break
            data = to_data(net, at, "WRITES") or to_data(net, at, "READS")
            if data:
                branch = "" if at == path[-1] else g.nodes[at].name
                break
        tail = chain(g, net, data)[1:]
        found.append(
            Trail(
                steps=chain(g, net, path, changed),
                data=tail,
                branch=branch,
                entry=start in entering,
                sure=start not in paths or paths[start].confidence > 0.7,
            )
        )
    return found, len(starts)


def affected_rules(g, net, result, changed, reached):
    """Rules in the change, in what relies on it and in what it calls."""
    found = []

    def add(node, effect, after=0):
        for rule in rules_in(g, node, own=effect == "changed"):
            if rule.checked >= after:
                rule.effect = effect
                rule.tests = [g.nodes[t].name for t in reached.get(node.id, [])]
                found.append(rule)

    for i in sorted(changed):
        if g.nodes[i].kind in CALLABLE and g.nodes[i].layer != "test":
            add(g.nodes[i], "changed")
    order = {"refusal": 0, "decision": 1, "calculation": 2}
    found.sort(key=lambda r: order[r.kind])
    users = [a for a in result.affected if a.distance <= 4]
    users = [a for a in users if g.nodes[a.id].kind in CALLABLE]
    for a in [a for a in users if g.nodes[a.id].layer != "test"][:60]:
        node = g.nodes[a.id]
        # Only what the caller decides once the changed code has run.
        edge = net.get_edge_data(a.path[0], a.path[1])
        found_in = edge["edge"].evidence if edge else []
        lines = [e.line for e in found_in if e.path == node.path]
        # Data is read before it is judged, so there every rule counts.
        stored = g.nodes[a.path[1]].kind in STORES
        add(node, "depends", 0 if stored else min(lines, default=0))
    seen = set(changed) | {a.id for a in result.affected}
    layer = [i for i in changed if g.nodes[i].layer != "test"]
    budget = 60
    for _ in range(3):
        following = []
        for i in layer:
            for j in net.successors(i):
                if j in seen or net[i][j]["edge"].kind in STRUCTURE:
                    continue
                seen.add(j)
                following.append(j)
                if g.nodes[j].kind in CALLABLE and g.nodes[j].path and budget:
                    budget -= 1
                    add(g.nodes[j], "calls")
        layer = following
    return found


# How tests say what they expect, in the languages that are read.
ASSERTS = re.compile(
    r"\bassert\b|\w*(?:assert|expect|verify|should|raises|ensure|check)\w*\s*[.(]",
    re.IGNORECASE,
)
REFUSES = re.compile(
    r"raises|throws?\b|toThrow|assertThrows|rejects|revert|\b4\d\d\b|is4xx|bad_?request"
    r"|forbidden|unauthori[sz]ed|not_?found|conflict|unprocessable|error|invalid|reject"
    r"|refus|declin|denied|\bfail|not_?allowed|\bcannot\b|\bmust\b",
    re.IGNORECASE,
)


def tests_of(g, net, key):
    """Every test that runs some code, found by following its callers."""
    found = set()
    seen = {key}
    queue = deque([key])
    while queue:
        at = queue.popleft()
        for before in net.predecessors(at):
            if before in seen or net[before][at]["edge"].kind in STRUCTURE:
                continue
            seen.add(before)
            queue.append(before)
            if is_test(g.nodes[before]):
                found.add(before)
    return found


def suggested(g, net, result, ways, rules, changed, reached):
    """What to test, with what no test reaches yet first."""
    checks = []
    wording = {}

    def written(test):
        """A test's own code, with that of the helpers it calls in the tests."""
        if test not in wording:
            near = [test]
            near += [i for i in net.successors(test) if g.nodes[i].layer == "test"]
            parts = [g.nodes[test].name]
            for n in (g.nodes[i] for i in near):
                lines = g.sources.get(n.path, "").splitlines()
                parts.append("\n".join(lines[n.start_line - 1 : n.end_line]))
            wording[test] = "\n".join(parts)
        return wording[test]

    def doubted(node, rule):
        """What the tests that run some code leave open, or an empty string."""
        tests = tests_of(g, net, node.id)
        if not tests:
            return ""
        if not any(ASSERTS.search(written(t)) for t in tests):
            return "The tests that run this do not seem to check any result."
        if rule and rule.kind == "refusal":
            said = max(re.split(r"[…{}]", rule.text), key=len).strip().lower()
            for t in tests:
                text = written(t)
                if REFUSES.search(text) or len(said) > 5 and said in text.lower():
                    return ""
            return "Tests run this, but none seems to look for the refusal."
        return ""

    def add(kind, title, hint, node, line=0, rule=None):
        tests = [g.nodes[t].name for t in reached.get(node.id, [])]
        checks.append(
            Check(
                kind=kind,
                title=title,
                hint=hint,
                missing=not tests,
                doubt=doubted(node, rule) if tests else "",
                tests=tests,
                node=node.id,
                path=node.path,
                line=line or node.start_line,
            )
        )

    ruled = set()
    for r in rules:
        if r.effect == "calls":
            continue
        ruled.add(r.node)
        if r.kind == "refusal":
            title = f"“{r.text}” when {r.when}"
        elif r.kind == "decision":
            title = f"{r.name} {r.text[:1].lower()}{r.text[1:]} when {r.when}"
        else:
            title = f"{r.name} works out {r.text}" + (f" when {r.when}" * bool(r.when))
        hint = boundary(r)
        if r.kind == "calculation":
            hint = hint or "Try an ordinary value, zero and a very large one."
        elif r.kind == "refusal":
            hint = hint or "Try one request that is refused and one that is accepted."
        add("rule", title, hint, g.nodes[r.node], r.line, r)
    for way in ways:
        first = way.steps[0]
        if not way.entry:
            continue
        node = g.nodes[first.id]
        hint = {
            "endpoint": "Send a valid request and check the reply.",
            "cics_txn": "Run the transaction once with ordinary input.",
            "jcl_job": "Run the job on a small file and compare the output.",
        }.get(node.kind, "Run it once from start to finish.")
        if first.name.startswith("PAGE "):
            hint = "Open the page and go through what it is for."
        if way.data and way.data[-1].verb == "writes":
            hint += f" Then check what was saved to {way.data[-1].name}."
        add("entry", f"{first.name} still works from start to finish", hint, node)
    for i in sorted(changed):
        n = g.nodes[i]
        if n.kind in CALLABLE and n.layer != "test" and i not in ruled:
            if reached.get(i) or n.kind == "program" or implicit(n):
                continue
            hint = "Write one ordinary case and one that should fail."
            add("unit", f"{n.name} does its job on its own", hint, n)
    # What an API runs first is checked together with the API.
    handlers = {s.id for w in ways if w.entry for s in w.steps[1:2]}
    for a in result.affected:
        n = g.nodes[a.id]
        if a.distance > 1 or n.kind not in CALLABLE or n.layer == "test":
            continue
        if n.id in handlers:
            continue
        if not is_entry(n) and n.id not in ruled and not reached.get(n.id):
            hint = f"It uses {g.nodes[a.path[1]].name} directly."
            add("caller", f"{n.name} still gets what it expects", hint, n)
    checks.sort(key=lambda c: (not c.missing, not c.doubt))
    return checks


def stops(g, changed, ways):
    """Calls made on the way whose target cannot be followed, unknown ones first."""
    told = beyond(g)
    on_the_way = [*changed, *(s.id for w in ways for s in w.steps)]
    place = {i: n for n, i in reversed(list(enumerate(on_the_way)))}
    found = {}
    for e in g.edges:
        if e.src not in place or e.resolution != "unresolved" or e.kind != "CALLS":
            continue
        name = g.nodes[e.dst].qualname
        what = told(name)
        if what == "language":
            continue
        at = e.evidence[0]
        found.setdefault(
            (e.src, name),
            Stop(
                id=e.src,
                by=g.nodes[e.src].name,
                name=name,
                path=at.path,
                line=at.line,
                known=what == "library",
            ),
        )
    order = sorted(found, key=lambda k: (found[k].known, place[k[0]], found[k].line))
    return [found[k] for k in order]


def relying(g, result):
    """How many functions and entry points rely on the change, tests left out."""
    return sum(
        n.layer != "test" and (n.kind in CALLABLE or n.is_entry_point)
        for n in (g.nodes[a.id] for a in result.affected if a.confidence)
    )


def verdict(level, users, missing, tests):
    """What to do about a change, in a sentence or two that fit the reasons given."""
    to_write = (
        "the missing test below"
        if missing == 1
        else f"the {missing} missing tests below"
        if missing <= 10
        else "tests for the top of the list below"
    )
    by_hand = (
        "No test was found that reaches this, so try it by hand before you ship it."
    )
    if level == "High":
        if missing:
            return f"Write {to_write} before you ship this."
        return "Run the tests below before you ship this." if tests else by_hand
    if level == "Medium":
        if missing:
            return f"Write {to_write}, then run the rest of the checklist."
        return "Safe to ship once the tests below pass." if tests else by_hand
    if not users:
        return "Nothing else was found to use this. A quick check is enough."
    if users < 5:
        return "Little depends on this. A quick check is enough."
    return (
        f"A mistake here seldom spreads, but {users} places rely on it. Keep what it takes "
        "and returns the same, and "
        + ("run the tests below." if tests else f"first write {to_write}.")
    )


def judge(result, broken, design):
    """Puts what is known about the edit itself before what was estimated."""
    known = [Reason(text=t, about="chance", because=FAILS) for t in broken]
    harm = []
    if design:
        for text, because, found in (
            (
                "It breaks what the API promises",
                "Programs that call it stop working, and we cannot see them",
                breaking(design.api),
            ),
            (
                "It changes stored data for good",
                "Undoing the change does not bring the data back",
                breaking(design.data),
            ),
            (
                "It breaks a layer rule set for this project",
                "The team agreed on this rule to keep parts apart",
                design.violations,
            ),
        ):
            if found:
                said = f"{text}: {found[0]}"
                known.append(Reason(text=said, about="chance", because=because))
        if design.guards:
            text = f"It changes a check: {design.guards[0].text}"
            because = "A weaker check lets in what was kept out"
            harm.append(Reason(text=text, about="harm", because=because))
        if design.cycles:
            text = f"It creates a circular dependency: {design.cycles[0]}"
            result.reasons.append(Reason(text=text))
    if not known and not harm:
        return
    result.reasons = [*known, *harm, *result.reasons]
    answers = result.answers
    if harm:
        before = [a.why for a in answers if a.key == "harm" and a.says == "Yes"]
        why = "; ".join([*before, harm[0].text])
        rest = [a for a in answers if a.key != "harm"]
        answers = [*rest, answer("harm", "Yes", why, False)]
    found = grade(
        result.risk,
        harm or any(a.key == "harm" and a.says == "Yes" for a in answers),
        known="It is known to break something, so nothing had to be estimated"
        if known
        else "",
        answers=answers,
    )
    result.risk, result.level, result.says = found.score, found.level, found.says
    result.answers = found.answers


def build(g, ids, net=None, reading=None, design=None, recent=None, spread=None):
    """The report for some code, or for a diff that was read as `reading`.

    `spread` is what feels the change and where work enters, for a caller that followed
    the effect already. The report is then about just that, and says the same.
    """
    net = net or network(g)
    broken = reading.broken if reading else []
    if spread is None:
        result = impact(g, ids, net, recent)
        changed = contents(g, result.changed, net)
    else:
        # A file whose own lines changed. Its functions did not.
        loose = {i for i in ids if g.nodes[i].kind in ("module", "file")}
        result = impact(g, ids - loose, net, recent)
        changed = contents(g, result.changed, net) | loose
        result.changed = sorted({*result.changed, *loose})
        result.affected, result.entries = spread
        touched = {*changed, *(a.id for a in result.affected)}
        result.tests = sorted(i for i in touched if is_test(g.nodes[i]))
    reached = tested_by(g, net)
    named = [g.nodes[i] for i in result.changed]
    subject = (
        named[0].name
        if len(named) == 1
        else count(len(named), "piece of code", "pieces of code")
    )
    if not ids:
        text = "It changes no function, class or data that is indexed"
        if reading and reading.moved and not broken:
            text = f"Nothing indexed still uses {some(reading.moved, 3)}"
        result.reasons = [] if broken else [Reason(text=text)]
    judge(result, broken, design)
    ways, way_count = trails(g, net, result, changed)
    rules = affected_rules(g, net, result, changed, reached)
    checks = suggested(g, net, result, ways, rules, changed, reached)
    missing = sum(c.missing for c in checks)
    ends = stops(g, result.changed, ways)
    sure = basis(g, net, result, sum(not s.known for s in ends))
    wide = bool(ids) and sure.level == "Thin"
    order, related = choose(
        g, net, changed, result.tests, reading.wording if reading else "", wide
    )
    result.tests = [i for i in order if i not in related]
    tests = [step(g, i) for i in order]
    for t in tests:
        t.verb = "names the same things" if t.id in related else "runs the change"
    advice = verdict(result.level, relying(g, result), missing, len(tests))
    if not ids:
        subject, advice = "This change", "Existing code behaves as it did before."
        if reading and reading.moved:
            advice = "Run your tests once to be sure that nothing else needs it."
    if broken:
        advice = (
            "Update the code that still uses what this takes away, or it will fail."
        )
    report = Report(
        subject=subject,
        changed=[step(g, i, changed=True) for i in result.changed],
        advice=advice,
        impact=result,
        basis=sure,
        trails=ways,
        trail_count=way_count,
        rules=rules[:30],
        rule_count=len(rules),
        checks=checks[:30],
        check_count=len(checks),
        missing=missing,
        unsure=sum(bool(c.doubt) for c in checks),
        tests=tests[:30],
        test_count=len(tests),
        stops=ends[:12],
        stop_count=len(ends),
        notes=[
            *(reading.notes() if reading else []),
            *(
                ["The links here are thin, so more tests are listed than usual"]
                if wide and related
                else []
            ),
            *filter(None, [gap(g.skipped, len(g.sources)).rstrip(".")]),
        ],
        design=design,
    )
    report.markdown = markdown(report)
    return report


def breaking(promises):
    return [p.text for p in promises if p.kind == "breaking"]


EFFECTS = {
    "changed": "in the changed code",
    "depends": "decided after the changed code runs",
    "calls": "enforced by code the change calls",
}


def told(promises):
    return [("Breaking: " if p.kind == "breaking" else "") + p.text for p in promises]


def markdown(report):
    """The report as text to paste into a pull request or a ticket."""

    def code(text):
        return "`" + " ".join(text.replace("`", "").split())[:300] + "`"

    result = report.impact
    names = [code(s.name) for s in report.changed]
    lines = [
        f"## Change report: {result.level.lower()} risk",
        "",
        f"**Change:** {some(names, 6) if names else 'no known code'}. {report.advice}",
        "",
        "### Why",
        *(f"- **{a.asks}** {a.says}. {a.why}." for a in result.answers),
        *(f"- {r.text}" for r in result.reasons if r.about != "spread"),
        *(f"- {n}" for n in report.notes),
        "",
        f"**Evidence: {report.basis.level.lower()}.** {report.basis.text}",
        "How far a mistake spreads was learned from mistakes planted in CodeAtlas. "
        "It is not the chance of a failure.",
    ]
    if report.trails:
        lines += ["", f"### What breaks ({report.trail_count})"]
        for way in report.trails:
            text = " → ".join(
                f"**{code(s.name)}**" if s.changed else code(s.name) for s in way.steps
            )
            if way.data:
                text += f"; then {code(way.branch)}" if way.branch else ""
                for s in way.data[:-1]:
                    text += f" → {code(s.name)}"
                text += f" → {way.data[-1].verb} {code(way.data[-1].name)}"
            lines.append("- " + text)
    lines += ["", f"### Business rules affected ({report.rule_count})"]
    for r in report.rules:
        what = f"“{r.text}”" if r.kind == "refusal" else r.text
        when = f" when {code(r.when)}" if r.when else ""
        lines.append(f"- {what}{when} ({r.path}:{r.line}, {EFFECTS[r.effect]})")
    if not report.rules:
        lines.append("- None found")
    lines += ["", f"### Test checklist ({report.missing} missing)"]
    for c in report.checks:
        state = "no test yet" if c.missing else f"reached by {code(c.tests[0])}"
        lines.append(f"- [ ] {c.title} ({state}). {c.doubt or c.hint}".rstrip())
    if report.tests:
        lines.append(
            f"- [ ] Run {count(report.test_count, 'existing test')}: "
            + some([code(t.name) for t in report.tests], 5)
        )
    if report.stops:
        lines += ["", f"### Where this analysis stops ({report.stop_count})"]
        for s in report.stops[:5]:
            why = "a library" if s.known else "the source does not say what this is"
            lines.append(f"- {code(s.by)} → {code(s.name)} ({s.path}:{s.line}, {why})")
    if report.design:
        for title, found in (
            ("Changes to the API", told(report.design.api)),
            ("Changes to stored data", told(report.design.data)),
            ("Checks and permissions that differ", told(report.design.guards)),
            ("Layer rules broken", report.design.violations),
            ("New circular dependencies", report.design.cycles),
            ("New links between domains", report.design.crossings),
        ):
            if found:
                lines += ["", f"### {title} ({len(found)})"]
                lines += [f"- {code(row)}" for row in found[:15]]
        if report.design.known:
            links = count(report.design.known, "link", "links")
            lines += ["", f"{links} that break a layer rule were there before."]
    return "\n".join(lines)

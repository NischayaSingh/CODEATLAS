"""Business-process view: decisions, data access and hand-offs in execution order."""

import re

from .flow import Diagram, Road, Stop
from .statements import procedure, statements

CALLS = {"CALLS", "PERFORMS", "CALLS_PROGRAM", "INSTANTIATES"}
DATA = {
    "READS": "Read",
    "WRITES": "Save to",
    "DATA_READ": "Read",
    "DATA_WRITE": "Save to",
}
LIMIT = 90


def humanize(name):
    name = name.split("~")[0]
    if " " in name or "/" in name:
        return name
    name = re.sub(r"^\d+[-_]", "", name)
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)
    name = re.sub(r"[-_]+", " ", name).strip()
    return name[:1].upper() + name[1:].lower() if name else "Step"


def question(text):
    text = re.sub(
        r"^(?:\w+\s*:\s*)?(?:else\s+)?(if|elif|switch|select case|match|EVALUATE|IF)\b",
        "",
        text,
        flags=re.I,
    )
    text = " ".join(text.split()).rstrip("{:").strip()
    if text.upper() == "TRUE":
        return "Which condition applies?"
    if text.startswith("(") and text.endswith(")"):
        text = text[1:-1]
    return (text[:70] or "Which case") + "?"


# A returned status that refuses the request is a rejection, not a normal exit.
REFUSAL = re.compile(
    r"""["'](declined|rejected|denied|refused|blocked|flagged|failed|review|invalid[\w ]*"""
    r"""|insufficient[\w ]*)["']""",
    re.IGNORECASE,
)


def rejection(text):
    message = re.search(r"""["']([^"']{3,80})["']""", text)
    if message:
        return "Reject: " + message[1]
    kind = re.search(r"(?:raise|throw)\s+(?:new\s+)?([\w.]+)", text)
    return "Fail: " + humanize(kind[1].split(".")[-1]) if kind else "Stop with error"


def transformation(text):
    """A short description when a statement derives a new value."""
    cobol = re.match(
        r"(COMPUTE|ADD|SUBTRACT|MULTIPLY|DIVIDE|STRING|UNSTRING)\b\s*(.*)", text
    )
    if cobol:
        return (cobol[1].title() + " " + cobol[2])[:80]
    assign = re.match(
        r"(?:(?:final\s+)?[\w<>\[\]]+\s+)?([A-Za-z_][\w.%]*)\s*(?:[+\-*/]?=)(?!=)\s*(.+?);?$",
        text,
    )
    if assign and re.search(
        r"[\w)\]]\s*[+\-*/%]\s*[\w(\[]|\b(sum|round|min|max|format|join|map)\s*\(",
        assign[2],
    ):
        return f"Derive {assign[1]} = {assign[2]}"[:80]
    return ""


def merge(roads):
    """One line between two steps, even when both answers lead the same way."""
    together = {}
    for road in roads:
        key = (road.src, road.dst)
        if key not in together:
            together[key] = road
        elif road.label and road.label not in together[key].label.split(" / "):
            old = together[key]
            joined = " / ".join(filter(None, [old.label, road.label]))
            together[key] = Road(src=old.src, dst=old.dst, label=joined)
    return list(together.values())


def business(g, key):
    start = g.nodes[key]
    first = procedure(g, start)
    result = Diagram()
    if not first:
        return result
    outgoing = {}
    for e in g.edges:
        if e.kind != "CONTAINS":
            outgoing.setdefault(e.src, []).append(e)

    def add(label, kind, node, line, incoming, callees=()):
        identity = "b" + str(len(result.stops))
        result.stops.append(
            Stop(
                id=identity,
                label=label,
                kind=kind,
                symbol=node.id,
                line=line,
                callees=list(callees),
            )
        )
        result.roads.extend(
            Road(src=src, dst=identity, label=text) for src, text in incoming
        )
        return identity

    def uses(node, item):
        """Edges whose evidence sits on this statement's own header lines."""
        nested = [s.line for _, body in item.branches for s in body]
        end = min(nested) - 1 if nested else item.end
        found = []
        for e in outgoing.get(node.id, []):
            for ev in e.evidence:
                if item.line <= ev.line <= max(item.line, end):
                    found.append((ev.line, e))
                    break
        return [e for _, e in sorted(found, key=lambda p: p[0])]

    def effects(node, item, incoming, stack):
        """Data access and calls performed by one statement, in order."""
        handled = False
        used = uses(node, item)
        # The argument of f(g(x)) runs before f.
        if item.text.count("(") > 1:
            used = sorted(
                used, key=lambda e: -item.text.find(g.nodes[e.dst].name + "(")
            )
        for e in used:
            target = g.nodes[e.dst]
            if len(result.stops) >= LIMIT:
                break
            if e.kind in DATA and target.kind in {
                "table",
                "datafile",
                "common_block",
                "field",
            }:
                if target.kind == "field":
                    continue
                incoming = [
                    (
                        add(
                            f"{DATA[e.kind]} {target.name}",
                            "data",
                            node,
                            item.line,
                            incoming,
                            [target.id],
                        ),
                        "",
                    )
                ]
                handled = True
            elif e.kind == "HTTP_CALLS":
                incoming = [
                    (
                        add(
                            "Call " + target.name, "external", node, item.line, incoming
                        ),
                        "",
                    )
                ]
                handled = True
            elif e.kind in CALLS and target.path:
                handled = True
                if target.kind == "class":
                    continue
                inner = procedure(g, target)
                if inner and trivial(inner):
                    continue
                label = humanize(target.name)
                step = add(
                    label, "call", target, target.start_line, incoming, [target.id]
                )
                incoming = [(step, "")]
                if inner and inner.id not in stack and len(stack) < 4:
                    fall, returns = walk(
                        inner, statements(g, inner), incoming, stack | {inner.id}
                    )
                    incoming = list(dict.fromkeys(fall + returns))
        return incoming, handled

    def trivial(node):
        """Accessors add noise to a process diagram."""
        if not re.match(r"(get|is|set|to)[A-Z_]|__", node.name):
            return False
        items = statements(g, node)
        return len(items) <= 1 and not any(
            e.kind in DATA or e.kind == "HTTP_CALLS" for e in outgoing.get(node.id, [])
        )

    def meaningful(node, item):
        if item.kind == "raise" or uses(node, item) or transformation(item.text):
            return True
        return any(meaningful(node, s) for _, body in item.branches for s in body)

    def walk(node, items, incoming, stack):
        """Return (open ends that fall through, ends that returned early)."""
        returns = []
        for item in items:
            if len(result.stops) >= LIMIT or not incoming:
                break
            if item.kind in {"if", "switch"}:
                if not any(
                    meaningful(node, s) or s.kind == "return"
                    for _, body in item.branches
                    for s in body
                ) and not uses(node, item):
                    continue
                incoming, _ = effects(node, item, incoming, stack)
                decision = add(
                    question(item.text), "decision", node, item.line, incoming
                )
                ends = []
                labels = []
                for name, body in item.branches:
                    label = {"true": "yes", "false": "no"}.get(
                        name,
                        " ".join(
                            re.sub(r"^(WHEN|case)\b", "", name, flags=re.I).split()
                        )[:28],
                    )
                    labels.append(name)
                    fall, early = walk(node, body, [(decision, label)], stack)
                    ends += fall
                    returns += early
                if item.kind == "switch" and not any(
                    "default" in n.lower() or "OTHER" in n for n in labels
                ):
                    ends.append((decision, "otherwise"))
                incoming = list(dict.fromkeys(ends))
            elif item.kind == "loop":
                if not meaningful(node, item):
                    continue
                header = (
                    re.sub(r"^do\s*(\d+\s+)?", "", item.text).rstrip(":{ ")
                    or "until exit"
                )
                loop = add("Repeat " + header[:70], "loop", node, item.line, incoming)
                incoming, _ = effects(node, item, [(loop, "")], stack)
                fall, early = walk(node, item.branches[0][1], incoming, stack)
                returns += early
                result.roads.extend(
                    Road(src=src, dst=loop, label="next")
                    for src, _ in fall
                    if src != loop
                )
                incoming = [(loop, "done")]
            elif item.kind in {"block", "try"}:
                incoming, _ = effects(node, item, incoming, stack)
                body = item.branches[0][1] if item.branches else []
                incoming, early = walk(node, body, incoming, stack)
                returns += early
                for name, handler in item.branches[1:]:
                    if any(meaningful(node, s) for s in handler):
                        check = add(
                            f"On {name}"
                            if name not in ("else", "finally")
                            else name.title(),
                            "decision",
                            node,
                            handler[0].line,
                            incoming,
                        )
                        fall, early = walk(node, handler, [(check, "handle")], stack)
                        returns += early
                        incoming = list(dict.fromkeys(fall + [(check, "ok")]))
            elif item.kind == "raise":
                incoming, _ = effects(node, item, incoming, stack)
                add(rejection(item.text), "reject", node, item.line, incoming)
                incoming = []
            else:
                incoming, handled = effects(node, item, incoming, stack)
                change = transformation(item.text)
                if change and not handled:
                    incoming = [
                        (add(change, "transform", node, item.line, incoming), "")
                    ]
                if item.kind == "return":
                    refused = REFUSAL.search(item.text)
                    if refused:
                        word = humanize(refused[1].lower())
                        label = ("Hold for " if word == "Review" else "Reject: ") + word
                        add(label, "reject", node, item.line, incoming)
                    else:
                        returns += incoming
                    incoming = []
        return incoming, returns

    opening = {
        "endpoint": "Receive " + start.name,
        "cics_txn": "CICS transaction " + start.name,
        "jcl_job": "Batch job " + start.name,
        "jcl_step": "Batch step " + start.name,
        "program": "Run program " + start.name,
    }.get(start.kind, humanize(start.name))
    begin = add(opening, "start", start, start.start_line, [], [first.id])
    ends = [(begin, "")]
    fall, returns = walk(first, statements(g, first), ends, {first.id})
    final = list(dict.fromkeys(fall + returns))
    if final:
        label = "Send response" if start.kind == "endpoint" else "Finished"
        add(label, "end", first, first.end_line, final)
    result.roads = merge(result.roads)
    return result

"""Business-process view: decisions, data access and hand-offs in execution order."""

import re

from ..adapters.java import closing
from .flow import Diagram, Road, Stop
from .statements import catches_all, procedure, statements

CALLS = {"CALLS", "REFERS_TO", "PERFORMS", "CALLS_PROGRAM", "INSTANTIATES"}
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


HTTP = {
    "400": "Bad request",
    "401": "Not signed in",
    "403": "Forbidden",
    "404": "Not found",
    "405": "Method not allowed",
    "409": "Conflict",
    "410": "Gone",
    "413": "Too large",
    "422": "Invalid data",
    "429": "Too many requests",
}
HTTP_NAMES = {
    "badrequest": "400",
    "unauthorized": "401",
    "forbidden": "403",
    "notfound": "404",
    "notallowed": "405",
    "conflict": "409",
    "gone": "410",
    "unprocessableentity": "422",
}
# A reply that turns the caller away, as web frameworks write it.
TURNED_AWAY = re.compile(
    r"HttpResponse(BadRequest|Forbidden|NotFound|NotAllowed|Gone)\b"
    r"|HttpStatus\.(BAD_REQUEST|UNAUTHORIZED|FORBIDDEN|NOT_FOUND|CONFLICT|GONE"
    r"|UNPROCESSABLE_ENTITY)"
    r"|ResponseEntity\.(badRequest|notFound|unprocessableEntity)\b"
    r"|\b(?:abort|(?:sendS|s)tatus(?:_code|Code)?|HTTPException|HttpResponse)\s*[=(:]\s*"
    r"(?:status(?:_code)?\s*=\s*)?(4\d\d)\b"
)
# A message kept for the person who asked: error = "Username is required."
COMPLAINT = re.compile(
    r"""(?:^|[\s.])\w*(?:error|err_?msg|message|reason)\w*(?:\[[^\]]+\])?"""
    r"""\s*(?:=(?!=)|\.(?:append|add)\()\s*f?["']([^"']{4,100})["']"""
    r"""|\badd_error\(.*?["']([^"']{6,100})["']\s*\)"""
    r"""|\b(?:set\w*(?:Error|Problem|Warning)|toast\.(?:error|warn\w*)|alert)\("""
    r"""\s*["'`]([^"'`]{6,100})["'`]""",
    re.IGNORECASE,
)
# COBOL has no exceptions: it moves a message to the screen or report.
SCREEN = re.compile(r"MOVE\s+['\"]([^'\"]{6,100})['\"]", re.IGNORECASE)
NEGATIVE = re.compile(
    r"\b(can ?not|not found|not a valid|not valid|invalid|must|already exists?|wrong"
    r"|exceeds?|over ?limit|expir\w+|insufficient|declined|denied|rejected|nothing to"
    r"|please enter|required|not allowed|not active)\b",
    re.IGNORECASE,
)


def refused(item):
    """What a statement says when it turns a request away, or an empty string."""
    text = item.text
    if item.kind == "raise":
        if re.match(r"(raise|throw|revert)\s*(\(\s*\))?;?$", text):
            return ""
        return rejection(text).partition(": ")[2]
    screen = SCREEN.match(text)
    if screen:
        said = screen[1].strip(" .")
        return said if NEGATIVE.search(said) else ""
    away = TURNED_AWAY.search(text)
    if away:
        said = message(text)
        return said if " " in said else http(away)
    if item.kind == "return":
        word = REFUSAL.search(text)
        if word:
            said = humanize((word[1] or word[2]).lower())
            return "Hold for review" if said == "Review" else said
    complaint = COMPLAINT.search(text)
    return tidy(next(filter(None, complaint.groups()))) if complaint else ""


# One quoted text, and whether it is the name of something: {"error": …}
QUOTED = re.compile(r"""(["'`])((?:\\.|(?!\1)[^\\]){3,}?)\1(\s*:)?""")
REASON = re.compile(
    r"""\b(?:message|msg|detail|reason|description)["']?\s*[:=]\s*"""
    r"""f?(["'`])((?:\\.|(?!\1)[^\\]){3,}?)\1""",
    re.IGNORECASE,
)


def message(text):
    """The words a statement gives as its reason, or an empty string."""
    named = REASON.search(text)
    quoted = [m[2] for m in QUOTED.finditer(text) if not m[3]]
    said = (
        named[2]
        if named
        else next((q for q in quoted if " " in q), quoted[0] if quoted else "")
    )
    return tidy(said)


def tidy(said):
    """A message as a reader sees it: {LIMIT} by its name, other values as "…"."""
    said = said.replace("${", "{")
    said = re.sub(r"\{([A-Z][A-Z0-9_]*)(:[^{}]*)?\}", r"\1", said)
    said = re.sub(r"\{(?:[^{}]|\{[^{}]*\})*\}|%[sd]", "…", said)
    said = re.sub(r"[\s:,;(\-–—]+…[\s).]*$", "", said).strip(" …")
    if re.fullmatch(r"[A-Z]+(_[A-Z0-9]+)+", said):
        return humanize(said)
    return shorten(said, 100)


def shorten(text, limit):
    """Cut at a word, and show that something is missing."""
    if len(text) <= limit:
        return text
    return text[: limit - 1].rsplit(" ", 1)[0].rstrip(" ,.(") + "…"


def http(match):
    name = next(filter(None, match.groups()))
    code = HTTP_NAMES.get(name.lower().replace("_", ""), name)
    return f"{HTTP.get(code, 'Refused')} (HTTP {code})"


def plain(text):
    """Java compares objects through methods; say what is being compared."""
    text = re.sub(
        r"([\w.()]+?)\.compareTo\(((?:[^()]|\([^()]*\))+)\)\s*(<=|>=|<|>|==|!=)\s*0\b",
        r"\1 \3 \2",
        text,
    )
    return re.sub(
        r"([\w.()]+?)\.signum\(\)\s*(<=|>=|<|>|==|!=)\s*0\b", r"\1 \2 0", text
    )


def question(text, limit=70):
    text = re.sub(
        r"^(?:\w+\s*:\s*)?(?:else\s+)?(if|elif|switch|select case|match|EVALUATE|IF)\b",
        "",
        text,
        flags=re.I,
    )
    text = " ".join(text.split()).rstrip("{:").strip()
    if text.upper() == "TRUE":
        return "Which condition applies?"
    if text.startswith("(") and closing(text, 0) == len(text) - 1:
        text = text[1:-1]
    return (shorten(plain(text), limit) or "Which case") + "?"


# A returned status that refuses the request is a rejection, not a normal exit.
REFUSAL = re.compile(
    r"""["'](declined|rejected|denied|refused|blocked|flagged|failed|review|invalid[\w ]*"""
    r"""|insufficient[\w ]*)["']"""
    # Status.DECLINED, Result.INSUFFICIENT_FUNDS
    r"""|\.((?-i:DECLINED|REJECTED|DENIED|REFUSED|BLOCKED|FLAGGED|FAILED|REVIEW"""
    r"""|INVALID\w*|INSUFFICIENT\w*))\b""",
    re.IGNORECASE,
)


def rejection(text):
    said = message(text)
    if said:
        return "Reject: " + said
    away = TURNED_AWAY.search(text)
    if away:
        return "Reject: " + http(away)
    broken = re.search(r"\b(?:HTTPException\(|status(?:_code)?\s*=)\s*(5\d\d)\b", text)
    if broken:
        return f"Fail: Server error (HTTP {broken[1]})"
    kind = re.search(
        r"(?:(?:raise|throw|revert)\s+(?:new\s+)?|\(\s*new\s+)([\w.]+)", text
    )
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
    if assign and re.match(r"[\[{]|dict\(", assign[2]):
        return ""  # a list of values, not a sum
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
                if item.kind == "switch" and not any(map(catches_all, labels)):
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
                    away = refused(item)
                    if away:
                        held = away.startswith("Hold for")
                        label = away.title() if held else "Reject: " + away
                        label = label.replace(" For ", " for ")
                        add(label, "reject", node, item.line, incoming)
                    else:
                        returns += incoming
                    incoming = []
        return incoming, returns

    page = start.kind == "endpoint" and start.name.startswith("PAGE ")
    opening = {
        "endpoint": "Receive " + start.name,
        "page": "Open page " + start.name[5:],
        "cics_txn": "CICS transaction " + start.name,
        "jcl_job": "Batch job " + start.name,
        "jcl_step": "Batch step " + start.name,
        "program": "Run program " + start.name,
    }.get("page" if page else start.kind, humanize(start.name))
    begin = add(opening, "start", start, start.start_line, [], [first.id])
    ends = [(begin, "")]
    for e in sorted(outgoing.get(start.id, []), key=lambda e: e.evidence[0].line):
        # Checks that a web framework runs before the handler.
        check = g.nodes[e.dst]
        if start.kind == "endpoint" and e.kind == "CALLS" and statements(g, check):
            stepped = add(
                humanize(check.name), "call", check, check.start_line, ends, [check.id]
            )
            fall, returns = walk(
                check, statements(g, check), [(stepped, "")], {first.id, check.id}
            )
            ends = list(dict.fromkeys(fall + returns)) or ends
    fall, returns = walk(first, statements(g, first), ends, {first.id})
    final = list(dict.fromkeys(fall + returns))
    if final:
        label = "Send response" if start.kind == "endpoint" else "Finished"
        label = "Show the page" if page else label
        add(label, "end", first, first.end_line, final)
    result.roads = merge(result.roads)
    return result

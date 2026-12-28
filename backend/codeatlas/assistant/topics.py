"""Ordinary questions, such as "How is the fee calculated?" or "What is the tax rate?".

The question names a subject and says what is wanted of it. The answer is the code that
does that, with the sums, checks or writes that are found in it. When only the names
match, nothing is claimed and the caller lists them as matches.
"""

import re
from bisect import bisect_right
from collections import Counter, defaultdict, deque
from functools import lru_cache
from typing import NamedTuple

from ..analysis.rules import rules_in
from ..indexing.coverage import unread
from ..views.architecture import architecture
from ..views.business import business

CALLABLE = {"function", "method", "paragraph", "program"}
STORES = {"table", "datafile", "common_block"}
ENTRIES = {"endpoint", "cics_txn", "jcl_job"}
USES = {"CALLS", "REFERS_TO", "ROUTES_TO", "EXECUTES", "PERFORMS", "CALLS_PROGRAM"}


class Wish(NamedTuple):
    """What a question wants to know about its subject."""

    asked: str  # how people say it
    names: str  # words that code with that job has in its name
    says: str  # how the answer begins


WISHES = {
    "sum": Wish(
        r"calculat|comput|work(s|ed)? out|determin|formula|charged?\b|appl(y|ied)|add up",
        "calculate compute calc total sum charge apply",
        "works this out",
    ),
    "check": Wish(
        r"check|validat|verif|allow|permit|refus|reject|prevent|enforc|block|protect"
        r"|detect|limited|decid",
        "check validate verify ensure require allow is can has reject edit",
        "checks this",
    ),
    "save": Wish(
        r"sav(e|ed|ing)|stor(e|ed|ing)|kept|keep|persist|insert|record(ed|s)?\b|written"
        r"|written|logged\b(?! in)",
        "save store insert record write persist put log",
        "saves this",
    ),
    "send": Wish(
        r"sen[dt]|notif|deliver|alert",
        "send notify deliver email mail post alert",
        "sends this",
    ),
    "make": Wish(
        r"creat|generat|produc|made|make|register|sign(ed)? ?up|open(ed)?\b|build|built",
        "create make new add register generate build open produce print write",
        "makes this",
    ),
    "remove": Wish(
        r"delet|remov|clos|cancel|eras|purg|clean",
        "delete remove close cancel purge clear prune clean",
        "removes this",
    ),
    "change": Wish(
        r"updat|edit|modif|chang|adjust",
        "update edit change modify set rewrite",
        "changes this",
    ),
    "show": Wish(
        r"print|show|display|render|format|look(s|ed)? like",
        "print show display render format view report",
        "shows this",
    ),
    "find": Wish(
        r"load|fetch|look(ed|s)? up|find|found|search|get|got|read|retriev",
        "load fetch find search get read lookup query",
        "gets this",
    ),
}
# Words that say nothing about the subject.
FILLER = set(
    """about above actual actually after again ago also always amount another any anyone
    anything apply applied around away back before being below best between bit both
    built came case come comes course current currently decide decided deal decides
    different does doing done down during each else ever everything exact exactly example
    first following for goes going good great happen happened happens hard here how
    into just keep kept kind know last least less let like line lines little long
    look looks made main make makes many may maybe mean means might more most much must
    need needed needs never new next nice not now number off often old once one only
    other our out over own part parts people place places please possible put quite
    rather really right same say second see should show side since small some someone
    something soon sort start still such sure take takes than thank thanks their them then
    there these they thing things think those through time times together too two type
    under until upon use using usually value values very want wanted wants was way ways
    well were whether while whole whose will without wonder work worked working works
    would write wrote yet you your code codebase program system software project file
    files function functions class classes method methods app application logic data
    database implemented defined handled located live lives done processed processing
    process implementation part""".split()
)
WORDS = {
    "maximum": ["max", "maximum", "limit", "cap", "most"],
    "max": ["max", "maximum", "limit", "cap"],
    "limit": ["limit", "max", "maximum", "cap", "threshold"],
    "minimum": ["min", "minimum", "floor"],
    "price": ["price", "cost", "total", "subtotal"],
    "cost": ["cost", "price", "total"],
    "fee": ["fee", "charge", "commission"],
    "tax": ["tax", "vat"],
    "salary": ["salary", "pay", "wage", "gross", "net"],
    "wage": ["wage", "pay", "salary", "gross"],
    "balance": ["balance", "bal"],
    "password": ["password", "passwd", "pwd", "pass"],
    "employee": ["employee", "emp", "staff"],
    "report": ["report", "rpt", "summary"],
    "statement": ["statement", "stmt", "stm"],
    "alert": ["alert", "notify", "notification", "notifier"],
    "notification": ["notification", "notify", "alert"],
    "fraud": ["fraud", "suspicious"],
    "interest": ["interest", "int"],
    "logout": ["logout", "signout", "logoff"],
    "post": ["post", "article", "blog"],
    "email": ["email", "mail", "smtp"],
    "menu": ["menu", "men"],
    "login": ["login", "signin", "signon", "logon", "authenticate"],
    "user": ["user", "usr"],
    "negative": ["negative", "positive"],
    "low": ["low", "insufficient", "below"],
    "large": ["large", "high", "big", "exceed"],
    "high": ["high", "large", "exceed"],
    "big": ["big", "large", "high", "exceed"],
    "empty": ["empty", "missing"],
}
# "Log in" is two words in a question and one in a name.
JOINED = [
    (re.compile(r"\b(log(ged|ging)?|sign(ed|ing)?) ?(in|on)(to)?\b"), "login"),
    (re.compile(r"\b(log(ged|ging)?|sign(ed|ing)?) ?(out|off)\b"), "logout"),
]
# These narrow a subject down, and can be left out when nothing matches them.
LOOSE = set("max minimum low large high default average daily monthly online".split())
# Who does it, which code seldom says.
DOERS = {"user", "customer", "person", "visitor", "admin", "client", "somebody"}
# A refusal says these by being one.
FAILING = {"fail", "refuse", "reject", "decline", "invalid", "wrong", "error"}
IRREGULAR = dict(
    paid="pay", sent="send", kept="keep", made="make", written="write", drawn="draw",
    shown="show", found="find", built="build", chosen="choose", taken="take",
    held="hold", sold="sell", bought="buy", spent="spend", given="give", run="run",
)  # fmt: skip
# Words for code itself, which are never what a question is about.
CODE = set(
    """api class database endpoint field file function line method module name page request
    script symbol table test variable""".split()
)
LITERAL = (
    r"(?:new\s+\w+\()?(?P<value>-?\d[\d_.,]*\d|-?\d|[\"'][^\"']{1,60}[\"']|true|false)"
)
# NAME = 5, final static X NAME = 5, real, parameter :: name = 5, NAME PIC 9 VALUE 5
CONSTANT = re.compile(
    r"^\s*(?:[\w<>\[\], ]+?(?:::|\s))?\s*(?P<name>[A-Za-z_]\w*)\s*(?::\s*[\w\[\]. ]+)?"
    r"\s*=\s*" + LITERAL + r"\)?\s*[;,]?\s*(?:[#!/].*)?$",
    re.I,
)
VALUE = re.compile(
    r"^.{0,7}\s*\d\d\s+(?P<name>[\w-]+)\s.*\bVALUE\s+(?:IS\s+)?"
    r"(?P<value>[+-]?\d[\d.,]*\d|[+-]?\d|'[^']*')",
    re.I,
)


@lru_cache(maxsize=60_000)
def parts(text):
    """The words in a name such as checkLogin or CHECK-LOGIN, without plural endings."""
    found = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])", text)
    return frozenset(singular(p.lower()) for p in found)


def singular(word):
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith("s") and not word.endswith(("ss", "us", "is")) and len(word) > 3:
        return word[:-1]
    return word


def forms(word):
    """A word as it is and as names have it: posted is post, moving is move."""
    found = {word, singular(word), IRREGULAR.get(word, word)}
    for end in ("ed", "ing"):
        if word.endswith(end) and len(word) > len(end) + 2:
            stem = word.removesuffix(end)
            found |= {stem, stem + "e", stem + "er"}
            if len(stem) > 3 and stem[-1] == stem[-2]:
                found.add(stem[:-1])
    return found


def subject(words, everyday, synonyms):
    """The things the question is about, each with the spellings code may use."""
    for pattern, name in JOINED:
        words = pattern.sub(name, words)
    # "This project" is the code, but "a project" is something the code is about.
    things = {
        singular(m[1])
        for m in re.finditer(r"\b(?:an?|each|every|new|my)\s+([a-z]+)", words)
    } - CODE
    groups = []
    verbs = []
    for word in re.findall(r"[a-z][a-z]+", words):
        stem = singular(word)
        if len(word) < 3 or {word, stem} & (FILLER | everyday) and stem not in things:
            if word in ("search", "print", "report"):
                verbs.append({word})
            continue
        verb = any(
            re.match(r"(?:" + w.asked + r")\w{0,3}$", word) for w in WISHES.values()
        )
        if verb and not {stem, *things} & {stem} & (WORDS.keys() | synonyms | things):
            verbs.append(forms(word))
            continue
        spellings = WORDS.get(stem) or synonyms.get(stem, [])
        group = {singular(s) for s in spellings} | forms(word)
        if group not in groups:
            groups.append(group)
    # "How does search work?" is about searching.
    return groups or verbs[:1]


def wish(words):
    """What the question asks for."""
    for pattern, name in JOINED:
        words = pattern.sub(name, words)
    if re.search(r"\bwhat happens (when|if)\b", words):
        return "check"
    found = [
        (m.start(), key)
        for key, w in WISHES.items()
        if (m := re.search(r"\b(?:" + w.asked + r")", words))
    ]
    if not found and re.match(r"\s*(can|may|must)\b", words):
        return "check"
    return min(found)[1] if found else ""


HEADER = re.compile(r"^.{0,6}\*+\s*(?:function|description|purpose)\s*:\s*(.+)", re.I)


def described(g):
    """What the people who wrote it say each piece of code does, by its id."""
    found = {}
    sources = {}
    for n in g.nodes.values():
        if n.kind not in CALLABLE or n.layer == "test" or n.path not in g.sources:
            continue
        lines = sources.setdefault(n.path, g.sources[n.path].splitlines())
        text = ""
        if n.kind == "program":
            for i, line in enumerate(lines[:40]):
                head = HEADER.match(line[:72])
                if head:
                    text = head[1]
                    # It may go on below, further to the right.
                    for more in lines[i + 1 : i + 3]:
                        rest = re.match(r"^.{0,6}\*\s{8,}([^*:]+)", more[:72])
                        if not rest:
                            break
                        text += " " + rest[1]
                    break
        elif n.lang == "py":
            body = "\n".join(lines[n.start_line - 1 : n.start_line + 12])
            doc = re.search(r":\s*\n\s*[rRuU]?(?:\"\"\"|''')\s*([^\n]+)", body)
            text = doc[1] if doc else ""
        else:
            above = lines[max(0, n.start_line - 2)] if n.start_line > 1 else ""
            note = re.match(r"\s*(?://+|\*|/\*+|!|C\s)\s*(.{8,}?)(?:\*/)?\s*$", above)
            text = note[1] if note else ""
        text = " ".join(re.split(r"\"\"\"|'''|\*/", text)[0].strip(" *").split())
        if len(re.findall(r"[A-Za-z]{2,}", text)) > 1:
            found[n.id] = text[:200]
    return found


class Places:
    """Which function each line of the project belongs to."""

    def __init__(self, g):
        self.g = g
        self.files = defaultdict(list)
        for n in g.nodes.values():
            if n.kind in CALLABLE and n.path and n.layer != "test":
                self.files[n.path].append(n)
        for nodes in self.files.values():
            nodes.sort(key=lambda n: (n.start_line, -n.end_line))
        self.starts = {p: [n.start_line for n in ns] for p, ns in self.files.items()}
        self.low = {p: g.sources.get(p, "").lower() for p in self.files}

    def all(self):
        return [n for nodes in self.files.values() for n in nodes]

    def at(self, path, line):
        nodes = self.files.get(path, [])
        for n in reversed(nodes[: bisect_right(self.starts.get(path, []), line)]):
            if n.end_line >= line:
                return n
        return None

    def whole(self, path):
        """What stands for a file, for lines outside every function."""
        if not self.files.get(path):
            return None
        kinds = ("class", "module", "copybook", "program")
        found = [n for n in self.g.nodes.values() if n.path == path and n.kind in kinds]
        return min(found, key=lambda n: kinds.index(n.kind), default=None)

    def lines(self, group):
        """(path, line, text) wherever one of these words is part of a name or text."""
        words = sorted(group)
        for path, whole in self.low.items():
            if not any(w in whole for w in words):
                continue
            for i, text in enumerate(self.g.sources[path].splitlines(), 1):
                low = text.lower()
                if any(w in low for w in words) and group & parts(text):
                    yield path, i, text.strip()

    def uses(self, name):
        """The functions that name a constant, with the first line that does."""
        found = {}
        pattern = re.compile(rf"(?<![\w-]){re.escape(name)}(?![\w-])", re.I)
        for path, whole in self.low.items():
            if name.lower() in whole:
                for i, text in enumerate(self.g.sources[path].splitlines(), 1):
                    n = pattern.search(text) and self.at(path, i)
                    if n:
                        found.setdefault(n.id, i)
        return found


def constants(g, groups):
    """Named numbers and texts whose name has every word of the subject."""
    found = []
    spelled = set().union(*groups)
    tests = {n.path for n in g.nodes.values() if n.layer == "test"}
    for path, source in g.sources.items():
        if path in tests:
            continue
        low = source.lower()
        if not any(word in low for word in spelled):
            continue
        rule = VALUE if path.lower().endswith((".cbl", ".cpy", ".cob")) else CONSTANT
        for i, text in enumerate(source.splitlines(), 1):
            low = text.lower()
            m = any(word in low for word in spelled) and rule.match(text)
            if not m or not hit(groups, parts(m["name"])):
                continue
            stem = parts(path.rsplit("/", 1)[-1].split(".")[0])
            if hit(groups, parts(m["name"]) | stem) == len(groups):
                found.append((m["name"], m["value"], path, i))
    return found


def hit(groups, words):
    return sum(bool(group & words) for group in groups)


def callers_of(g, node):
    return [
        g.nodes[e.src]
        for e in g.edges
        if e.dst == node.id and e.kind in USES and g.nodes[e.src].layer != "test"
    ]


def entry_above(g, node):
    """The nearest place where work arrives that leads to this code."""
    above = defaultdict(list)
    for e in g.edges:
        if e.kind in USES:
            above[e.dst].append(e.src)
    seen, todo = {node.id}, deque([node.id])
    while todo:
        i = todo.popleft()
        n = g.nodes[i]
        if n.is_entry_point and n.layer != "test" and i != node.id:
            return n
        for j in above[i]:
            if j not in seen:
                seen.add(j)
                todo.append(j)
    return None


def implied(rule):
    """What a comparison says without words: below a limit is low, above it is high."""
    found = parts(f"{rule.text} {rule.when}")
    if "<" in rule.when:
        found |= {"low", "below", "small"}
    if ">" in rule.when:
        found |= {"large", "high", "exceed", "limit"}
    return found


def about(w, words, everyday, synonyms, trace):
    """Answer from the code that the question is about; False when nothing does it."""
    groups = subject(words, everyday, synonyms)
    if not groups or len(groups) > 6:
        return False
    want = wish(words)
    # "Can the amount be negative?" is not answered by "Yes, this checks it".
    asked = re.match(r"\s*(does|do|(is|are) there|has|have)\b", words)
    yes = "Yes. " if asked and want != "check" else ""
    limits = [group for group in groups if group & {"max", "minimum", "threshold"}]
    if limits and re.match(r"\s*(is|are) there\b", words):
        if value_of(w, limits, trace, yes):
            return True
    value = re.search(
        r"\bwhat(?:'s| is| are)\b(?!.*\b(?:do|does|call|use)\b)"
        r"|\bhow (?:much|high|large|long)\b",
        words,
    )
    if value and value_of(w, groups, trace):
        return True
    if want == "save" or re.search(
        r"\bwhere\b.*\b(kept|stored|saved|live|go)\b", words
    ):
        if kept(w, groups, yes):
            trace.append("list_tables")
            return True
    trace.extend(["read_rules", "get_neighbors"])
    supposing = bool(re.search(r"\bwhat happens (when|if)\b", words))
    subjects = [g for g in groups if not g & FAILING] if supposing else groups
    failing = bool(subjects) and len(subjects) < len(groups)
    groups = subjects or groups
    finder = Finder(w.g, want or ("sum" if value else ""), supposing)
    finder.failing = failing
    actors = [g for g in groups if not g & DOERS]
    core = [g for g in actors if not g & LOOSE]
    tried = []
    for some in (groups, actors, core):
        if some and some not in tried:
            tried.append(some)
            best = finder.doers(some)
            if best:
                loose = some == core and core != actors
                tell(w, best, want, yes, words, finder.notes, loose)
                return True
    said = finder.spoken_of(groups)
    if said:
        trace.append("match_names")
        mentions(w, said, "No function is named after this. These lines mention it:")
        return True
    # The part of the subject that the code speaks of least says the most.
    # A word that is everywhere would only list noise.
    partly = [(group, finder.spoken_of([group], 40)) for group in groups]
    partly = [(sum(map(len, f.values())), g, f) for g, f in partly if f]
    size, group, found = min(partly, key=lambda p: p[0], default=(0, None, None))
    if size and len(groups) > 1:
        trace.append("match_names")
        spoken = re.findall(r"[a-z]+", words)
        known = next((t for t in spoken if singular(t) in group), min(group))
        there = set().union(*(parts(t) for f in found.values() for _, t in f))
        closest = min(group & there, default=known)
        said = f"mention “{known}”"
        if not forms(known) & there and closest not in forms(known):
            said = f"say “{closest}”, which is the closest to “{known}”"
        mentions(
            w, found, f"Nothing here covers the whole question. These lines {said}:"
        )
        return True
    if asked:
        w.add("Nothing in this code is named after that or mentions it.")
        return True
    return False


class Found(NamedTuple):
    score: float
    node: object
    # Rules, writes or lines that show it does what is asked.
    proof: list
    # Whether its name, its description or the proof says so. Otherwise it is only near.
    does: bool


class Finder:
    """Looks for the code that does what a question asks about."""

    def __init__(self, g, want, supposing):
        self.g, self.want, self.supposing = g, want, supposing
        self.failing = False
        self.places = Places(g)
        self.notes = described(g)
        self.verbs = set(WISHES[want].names.split()) if want else set()
        self.writes = defaultdict(list)
        for e in g.edges:
            if e.kind == "WRITES" and g.nodes[e.dst].kind in STORES:
                self.writes[e.src].append(e)

    def spoken_of(self, groups, most=0):
        """The lines that mention the subject, by the code they are in. The name of that
        code counts too: a line on overtime in gross_pay is about paying overtime.
        Nothing when there are more lines than `most`."""
        found = defaultdict(list)
        size = 0
        for path, line, text in self.places.lines(set().union(*groups)):
            n = self.places.at(path, line)
            name = parts(n.name) if n else set()
            if hit(groups, parts(text) | name) == len(groups):
                n = n or self.places.whole(path)
                if n:
                    found[n.id].append((line, text))
                    size += 1
                    if most and size > most:
                        return {}
        return found

    def doers(self, groups):
        g, every = self.g, len(groups)
        spelled = set().union(*groups)
        # Something called email does not send one.
        verbs = self.verbs - spelled or self.verbs
        named = {}
        for n in g.nodes.values():
            if n.kind not in CALLABLE or n.layer == "test" or not n.path:
                continue
            name = parts(n.name)
            around = parts(n.qualname) | parts(n.path.rsplit("/", 1)[-1].split(".")[0])
            note = self.notes.get(n.id, "").lower()
            for pattern, joined in JOINED:
                note = pattern.sub(joined, note)
            note = parts(note)
            own, near = hit(groups, name), hit(groups, around - name)
            whole = hit(groups, name | around | note) == every
            does = bool(verbs & (name | note)) if verbs else True
            if not whole or not (own or verbs & name or hit(groups, note) == every):
                continue
            # A longer name is about something more particular.
            extra = len([w for w in name - spelled - verbs if len(w) > 1])
            score = 3 * own + 1.5 * near + 1.5 * hit(groups, note) - 0.75 * extra
            score += 3 * does if verbs else 0
            named[n.id] = score + 0.5 * (n.metrics.fan_in > 0), does
        said = self.spoken_of(groups)
        pool = sorted(
            named, key=lambda i: (-named[i][0], -g.nodes[i].metrics.fan_in, i)
        )
        pool = pool[:40]
        pool += [
            i
            for i, _ in sorted(said.items(), key=lambda s: (-len(s[1]), s[0]))[:40]
            if i not in pool and g.nodes[i].kind in CALLABLE
        ]
        if self.supposing:
            # A condition seldom says all of it: any code on part of the subject counts.
            near = {i for group in groups for i in self.spoken_of([group])}
            near |= {
                n.id
                for n in self.places.all()
                if hit(groups, parts(n.qualname) | parts(n.path.rsplit("/", 1)[-1]))
            }
            pool += sorted(i for i in near - {*pool} if g.nodes[i].kind in CALLABLE)[
                :150
            ]
        best = []
        for i in pool:
            score, does = named.get(i, (0, False))
            proof = self.proof(g.nodes[i], groups, i in named, said.get(i, []))
            if proof or i in named and not self.supposing:
                known = does or bool(proof)
                score += 4 * bool(proof)
                best.append(Found(score, g.nodes[i], proof, known))
        best.sort(
            key=lambda b: (
                not b.does,
                -b.score,
                -b.node.metrics.fan_in,
                b.node.path,
                b.node.start_line,
            )
        )
        return best

    def proof(self, n, groups, named, said):
        if self.want == "save":
            return self.writes[n.id] if named or said else []
        name = parts(n.qualname if self.supposing else n.name)
        if self.want == "check" or self.supposing:
            kinds = ("refusal", "decision")
        else:
            kinds = ("calculation",)
        rules = [r for r in rules_in(self.g, n, own=True) if r.kind in kinds]
        exact = [
            r
            for r in rules
            if hit(groups, implied(r)) and hit(groups, implied(r) | name) == len(groups)
        ]
        if self.failing:
            # The refusals of code on the subject are how it fails.
            near = name | parts(n.path.rsplit("/", 1)[-1].split(".")[0])
            if hit(groups, near) == len(groups):
                return [r for r in rules if r.kind == "refusal"]
        if self.supposing:
            return [r for r in exact if r.when]
        if self.want in ("sum", "check"):
            return exact or (rules if named else [])
        if exact and not self.want:
            return exact
        # Otherwise a statement that names both the subject and the act.
        note = self.notes.get(n.id, "\0")
        return [
            (line, text)
            for line, text in said
            if self.verbs & parts(text)
            and line != n.start_line
            and note not in text
            and not re.match(r"[ru]?(\"\"\"|''')|#|//", text)
        ][:3]


def value_of(w, groups, trace, yes=""):
    g = w.g
    found = constants(g, groups)
    if not found or len(found) > 12:
        return False
    trace.append("read_constants")
    places = Places(g)
    files = {n.path: n for n in g.nodes.values() if n.kind in ("module", "file")}
    files |= {n.path: n for n in g.nodes.values() if n.kind in ("program", "copybook")}
    for name, value, path, line in found[:6]:
        where = files.get(path)
        w.add(
            f"{yes}`{name}` is **{value.strip(chr(39) + chr(34))}**, set in "
            f"{w.cite(where.id) if where else path} on line {line}."
        )
        users = places.uses(name)
        if where:
            users.pop(where.id, None)
        if users:
            w.add(
                "- Used by "
                + ", ".join(
                    f"{w.cite(i)} (line {at})" for i, at in [*users.items()][:5]
                )
                + "."
            )
    return True


def kept(w, groups, yes):
    g = w.g

    def names(store, group):
        # Mainframe names run together: ACCTDAT holds accounts.
        low = store.name.lower()
        return group & parts(low) or any(
            len(word) > 3 and word in low for word in group
        )

    stores = [
        n
        for n in g.nodes.values()
        if n.kind in STORES and all(names(n, group) for group in groups)
    ]
    users = defaultdict(lambda: ([], []))
    ids = {n.id for n in stores}
    for e in g.edges:
        if e.dst in ids and e.kind in ("WRITES", "READS"):
            if g.nodes[e.src].layer != "test":
                users[e.dst][e.kind == "READS"].append(e)
    # The one that most code uses comes first.
    stores = sorted(
        (n for n in stores if users[n.id][0]),
        key=lambda n: (-sum(map(len, users[n.id])), n.id),
    )
    for n in stores[:4]:
        writers, readers = users[n.id]
        kind = "data file" if n.kind == "datafile" else "table"
        w.add(f"{yes}It is kept in the {kind} {w.cite(n.id)}.")
        yes = ""
        for verb, edges in (("Written", writers), ("Read", readers)):
            if edges:
                more = f" and {len(edges) - 5} more" if len(edges) > 5 else ""
                w.add(
                    f"- {verb} by "
                    + ", ".join(
                        f"{w.cite(e.src)} (line {e.evidence[0].line})"
                        for e in edges[:5]
                    )
                    + more
                    + "."
                )
    return bool(stores)


def gist(g, node):
    """The lines that say what a short function gives back."""
    lines = g.sources.get(node.path, "").splitlines()[
        node.start_line - 1 : node.end_line
    ]
    if len(lines) > 15:
        return []
    return [
        (node.start_line + i, line.strip().rstrip(";"))
        for i, line in enumerate(lines)
        if re.match(r"\s*return\s+\S", line)
    ][:3]


def tell(w, best, want, yes, words, notes, close=False):
    g = w.g
    first = best[0]
    node = first.node
    says = WISHES[want].says if want else "does this"
    if not want and re.search(r"\bwhere\b|\b(which|what) (file|class|module)", words):
        says = "is where this happens"
    if close or not first.does:
        yes, says = "", "is the closest to that"
    w.add(f"{yes}{w.cite(node.id)} {says}, in `{node.path}` line {node.start_line}.")
    if node.id in notes:
        w.add(f"Its own description: “{notes[node.id]}”")
    steps = 0
    proof = list(first.proof[:8])
    if want == "check" and not close:
        # What a short check gives back can be the check itself.
        told = {r.line for r in proof if hasattr(r, "when")}
        proof += [
            (line, text)
            for line, text in gist(g, node)
            if line not in told and re.search(r"[<>=&|]| (and|or|in|not) ", text)
        ]
    for r in proof:
        steps += 1
        if isinstance(r, tuple):
            clean = r[1].replace("`", "").strip("* ")[:140]
            w.add(f"{steps}. `{clean}` · line {r[0]}")
        elif hasattr(r, "when"):
            when = f" when `{r.when}`" if r.when else ""
            # A sum is code; what is refused is a message.
            text = f"`{r.text}`" if r.kind == "calculation" else r.text
            w.add(f"{steps}. {text}{when} · line {r.line}")
        else:
            at = r.evidence[0].line if r.evidence else 0
            w.add(f"{steps}. Writes {w.cite(r.dst)} · line {at}")
    if not steps:
        stops = [
            s for s in business(g, node.id).stops if s.kind not in ("start", "end")
        ]
        for i, s in enumerate(stops[:8], 1):
            w.add(f"{i}. {s.label[:120]}" + (f" · line {s.line}" if s.line else ""))
        if len(stops) > 8:
            w.add(f"- {len(stops) - 8} further steps are in the Flow view.")
        for line, text in gist(g, node) if not stops else ():
            w.add(f"- `{text.replace(chr(96), '')[:140]}` · line {line}")
    callers = callers_of(g, node)
    entry = entry_above(g, node)
    if callers:
        seen = [*{c.id: c for c in callers}.values()]
        near = ", ".join(w.cite(c.id) for c in seen[:5])
        more = f" and {len(seen) - 5} more" if len(seen) > 5 else ""
        w.add(f"It is used by {near}{more}.")
    if entry and all(entry.id != c.id for c in callers):
        w.add(f"Work reaches it from {w.cite(entry.id)}.")
    others = [b for b in best[1:] if b.score >= 0.6 * first.score][:4]
    if others:
        w.add("**Related code**")
        for b in others:
            w.add(f"- {w.cite(b.node.id)} · {b.node.path}:{b.node.start_line}")


def mentions(w, said, opening):
    g = w.g
    w.add(opening)
    shown = 0
    # An import only says that the name is used further down.
    used = {
        i: [s for s in lines if not re.match(r"(import|from|COPY)\b", s[1])]
        for i, lines in said.items()
    }
    said = {i: lines for i, lines in used.items() if lines} or said
    for i, lines in sorted(said.items(), key=lambda s: (-len(s[1]), s[0])):
        for line, text in lines[:2]:
            if shown < 8:
                shown += 1
                clean = text.replace("`", "")[:120]
                w.add(f"- `{clean}` · {w.cite(g.nodes[i].id)} line {line}")
    total = sum(map(len, said.values()))
    if total > shown:
        w.add(f"- and {total - shown} more lines.")


# About the project as a whole ------------------------------------------------

SPOKEN = {
    "py": "Python",
    "java": "Java",
    "cbl": "COBOL and JCL",
    "f": "FORTRAN",
    "ts": "TypeScript and JavaScript",
    "sol": "Solidity",
}


def facts(w, words, trace):
    """Size, languages, libraries, and what the code cannot tell; False if not asked."""
    g = w.g

    def has(pattern):
        return re.search(pattern, words)

    if has(
        r"\blanguages?\b.*\b(written|used?|in)\b|written in|(what|which) (programming )?language"
    ):
        trace.append("count_lines")
        lines = Counter()
        for n in g.nodes.values():
            if n.kind == "file" and n.lang in SPOKEN and n.path in g.sources:
                lines[SPOKEN[n.lang]] += len(g.sources[n.path].splitlines())
        for n in g.nodes.values() if not lines else ():
            if n.path in g.sources and n.lang in SPOKEN:
                lines[SPOKEN[n.lang]] = max(lines[SPOKEN[n.lang]], n.end_line)
        total = sum(lines.values()) or 1
        w.add(
            f"{g.name} is written in "
            + ", ".join(f"{k} ({100 * v / total:.0f}%)" for k, v in lines.most_common())
            + ", by lines."
        )
        if g.skipped:
            w.add(
                f"Not read, because the language is not supported: {unread(g.skipped)}."
            )
        return True
    counted = has(
        r"\bhow many (?:\w+ )?(files|lines|functions|methods|classes|programs"
        r"|tables|endpoints|apis|routes|tests|paragraphs|copybooks|jobs)\b"
    )
    if counted or has(r"\bhow (big|large) is\b"):
        trace.append("count_symbols")
        own = [n for n in g.nodes.values() if n.path in g.sources]
        kinds = Counter(n.kind for n in own if n.layer != "test")
        tests = sum(n.layer == "test" and n.kind in CALLABLE for n in own)
        size = {
            "files": len(g.sources),
            "lines": sum(len(s.splitlines()) for s in g.sources.values()),
            "functions": kinds["function"] + kinds["method"],
            "classes": kinds["class"],
            "programs": kinds["program"],
            "paragraphs": kinds["paragraph"],
            "copybooks": kinds["copybook"],
            "jobs": kinds["jcl_job"],
            "APIs": kinds["endpoint"],
            "tables": sum(n.kind in STORES for n in g.nodes.values()),
            "tests": tests,
        }
        same = {
            "methods": "functions",
            "endpoints": "APIs",
            "apis": "APIs",
            "routes": "APIs",
        }
        one = same.get(counted[1], counted[1]) if counted else ""
        if one:
            w.add(f"There are **{size[one]:,}** {one}.")
        rest = [f"{v:,} {k}" for k, v in size.items() if v and k != one]
        w.add(f"{g.name} has " + ", ".join(rest) + ".")
        return True
    if has(
        r"\b(librar(y|ies)|frameworks?|third.?party|packages|external (systems?|services?|apis?))\b"
    ):
        trace.append("get_architecture")
        model = architecture(g, full=True)
        outside = [c for c in model.components if c.tier == "external"]
        if outside:
            w.add(
                "It relies on these outside systems and libraries, the most used first:"
            )
            for c in outside[:15]:
                w.add(f"- {w.cite(c.node_id) if c.node_id else c.label}")
            if len(outside) > 15:
                w.add(f"- and {len(outside) - 15} more in Architecture.")
        else:
            w.add("No outside library or system was found in the code.")
        return True
    if has(
        r"\bwho (wrote|made|built|created|maintains)\b|\bwhen was\b.*\b(written|made|changed)"
    ):
        w.add("The code does not say. History shows who changed what, and when.")
        return True
    if has(
        r"\bhow (do|can|should) (i|we|you) (run|install|start|deploy|set ?up|build|test)\b"
    ):
        w.add(
            "CodeAtlas reads code, not instructions, so look in the project's README for "
            "the commands. This is what can be started:"
        )
        return None
    if has(
        r"where (should|do|can) (i|we) (start|begin)|new to this|start reading|onboard"
    ):
        from ..views.tour import tour

        trace.append("get_tour")
        for i, s in enumerate(tour(g), 1):
            w.add(f"{i}. **{s.title}**: {w.cite(s.id)}. {s.note}")
        return bool(w.lines)
    return False

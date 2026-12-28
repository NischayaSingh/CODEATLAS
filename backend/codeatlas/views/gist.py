"""The gist of a project: what it is about, what it can do and the ideas behind it.

Nothing here is guessed. The opening is the project's own, from its README. The rest is
read from the code: where work arrives, which words its classes, tables and functions are
named after, and the way from a request to the data.
"""

import re
from collections import Counter, defaultdict, deque

from pydantic import BaseModel, Field

from ..analysis.rules import rules_in
from ..indexing.readme import opening, plain, sentences

CALLABLE = {"function", "method", "paragraph", "program"}
STORES = {"table", "datafile", "common_block"}
RUNS = {"CALLS", "REFERS_TO", "ROUTES_TO", "EXECUTES", "PERFORMS", "CALLS_PROGRAM"}
LANGUAGES = {
    "py": "Python",
    "java": "Java",
    "cbl": "COBOL",
    "jcl": "JCL",
    "f": "FORTRAN",
    "ts": "TypeScript or JavaScript",
    "sol": "Solidity",
}


class Ability(BaseModel):
    title: str
    text: str
    id: str


class Idea(BaseModel):
    """A thing the project is about, such as an order, and what the code does with it."""

    name: str
    text: str
    id: str
    files: int


class Leg(BaseModel):
    id: str
    name: str
    text: str


class Tool(BaseModel):
    name: str
    text: str


class Gist(BaseModel):
    about: str
    # Where the opening comes from: a file of the project, or nothing for the code.
    source: str = ""
    # The size and shape of it, in one sentence.
    shape: str
    does: list[Ability] = Field(default_factory=list)
    ideas: list[Idea] = Field(default_factory=list)
    journey: list[Leg] = Field(default_factory=list)
    tools: list[Tool] = Field(default_factory=list)


# What a newcomer may not know. Only what is found in the code is shown.
TOOLS = {
    "flask": ("Flask", "a small web framework for Python"),
    "django": ("Django", "a web framework for Python with a database layer"),
    "fastapi": ("FastAPI", "a Python framework for web APIs"),
    "starlette": ("Starlette", "the web toolkit under FastAPI"),
    "sqlalchemy": ("SQLAlchemy", "reads and writes databases from Python"),
    "sqlite3": ("SQLite", "a database kept in one file"),
    "pydantic": ("Pydantic", "checks that data has the right shape"),
    "werkzeug": ("Werkzeug", "the web toolkit under Flask"),
    "jinja2": ("Jinja", "fills in page templates"),
    "click": ("Click", "builds command line tools"),
    "celery": ("Celery", "runs jobs in the background"),
    "requests": ("Requests", "calls other web services"),
    "httpx": ("HTTPX", "calls other web services"),
    "numpy": ("NumPy", "fast sums on large tables of numbers"),
    "pandas": ("pandas", "works with tables of data"),
    "torch": ("PyTorch", "trains and runs neural networks"),
    "sklearn": ("scikit-learn", "machine learning"),
    "pytest": ("pytest", "runs the tests"),
    "networkx": ("NetworkX", "works with networks of linked things"),
    "tree_sitter": ("Tree-sitter", "reads source code into a tree"),
    "litellm": ("LiteLLM", "talks to AI language models"),
    "stripe": ("Stripe", "takes card payments"),
    "boto3": ("AWS SDK", "uses Amazon's cloud services"),
    "redis": ("Redis", "a fast store in memory"),
    "psycopg2": ("PostgreSQL", "a database server"),
    "psycopg": ("PostgreSQL", "a database server"),
    "react": ("React", "builds the screens in the browser"),
    "react-dom": ("React", "builds the screens in the browser"),
    "vue": ("Vue", "builds the screens in the browser"),
    "express": ("Express", "a small web server for JavaScript"),
    "three": ("three.js", "draws 3D in the browser"),
    "d3": ("D3", "draws charts in the browser"),
    "axios": ("Axios", "calls other web services"),
    "zod": ("Zod", "checks that data has the right shape"),
    "prisma": ("Prisma", "reads and writes databases from JavaScript"),
    "mongoose": ("MongoDB", "a database of documents"),
    "springframework": ("Spring", "a Java framework for services"),
    "hibernate": ("Hibernate", "keeps Java objects in a database"),
    "persistence": ("JPA", "keeps Java objects in a database"),
    "junit": ("JUnit", "runs the tests"),
    "openzeppelin": ("OpenZeppelin", "ready-made, reviewed smart contracts"),
    "cics": ("CICS", "runs the screens on a mainframe"),
    "db2": ("Db2", "IBM's database"),
    "ims": ("IMS", "IBM's older database and transaction system"),
    "mq": ("MQ", "passes messages between programs"),
}
# Words about how code is built. The ideas of a project are what is left.
CRAFT = set(
    """abstract access action actions active adapter add after all alias any api app append
    application apply args argument array async attribute attrs auto back backend base basic
    batch before begin binary block body bool boolean bridge buffer build builder bulk button
    bytes cache call callback case catch cell chain change char check child children choice
    choose class clean cleanup clear cli client clone close code col collect collection column
    command common compare compile complete component compute config configuration configure
    connect connection constant constraint construct container content context controller
    convert copy core count create creation ctx current custom daily data database date
    datetime db debug decode decorator default define delete dep depth desc description
    deserialize detail dialog dict diff dir directory dispatch display do doc docs domain done
    down draw drop dto dump each edit element empty enable encode end endpoint engine ensure
    entity entry enum env equal error evaluate event exception exec execute exist exit expect
    explain export expression extend extension extra extract factory fail failed failure fallback
    fetch field file filter final find finish first fix flag float flush folder for form format
    forward frame from frontend full func function gen general generate generic get getter given
    global group guard handle handler has hash head header height hello help helper hidden home
    hook html http id identity if impl implementation import in index info init initial initialize
    input insert inspect instance int integer interface internal invalid is item iter iterator
    job join js json keep key keyword kind label lambda last layer layout lazy left len length
    level lib library limit line link list listen listener load loader local lock log logger
    logic long lookup loop low main make manage management manager map mapper mapping mark match
    max merge message meta metadata method middleware migrate migration migrations min mixin mock
    mode model models module monitor mount move multi multiple name names native near nested new
    next node none normal normalize not note notice null num number object off old on one only op
    open operation option options or order_by origin other out outer output own package page pair
    panel param params parent parse parser part parts patch path pattern pending perform pick
    place plain plugin point pool pop populate port position post prefix prepare present previous
    print private process processor program project promise prop properties property props
    protocol provider proxy public pull push put query queue quick quote raise random range raw
    read reader ready real rebuild receive record redirect reduce ref refresh regex register
    registry relation release reload remote remove rename render repeat replace repo repository
    request require reset resolve resolver resource response rest restore result results retry
    return right role root route router row rule run runner safe sample save scan schema scope
    screen script search section seed select selected selection self send separator sequence
    serialize serializer server service services session set setting settings setup shape share
    shared show side signal simple single size skip slice slot small socket sort source spec
    split sql stack stage standard start state static stats status step stop storage store str
    stream string strip structure stub style sub submit success suite super support sync syntax
    system tab table tag target task temp template test tests text that the then this thread
    time title to toggle token tool top total trace transform tree trigger try tuple type types
    ui unit unknown unset up update upload uri url use used user_id util utility utils valid
    validate validation validator value values var variable version via view views visible visit
    wait walk watch web when where widget width window with without word work worker wrap wrapper
    write writer xml yaml yes zero about above across against also always and are but by can
    could did does during ever every followed following has have having here his how into its
    just like make many may more most much must never no nor now of once onto our over per same
    see should since so some such than their them there these they those through under until upon
    very was way we well were what which while who whom whose why will within would you your
    abend accept bms cbl cics cobol copybook ctl dcl dfh eof exec filler flow go goback init ims
    int jcl map maps occurs paragraph para perform pic redefines sec section sect subroutine
    vsam working ws implicit real none namelist contains private abs sys std java com org net
    lang impl javax jakarta springframework bean autowired override void py ts tsx jsx css
    aws dat txt ps csv pdf uuid typing notify trace demo example mail auto msg arch ver
    cls kwargs dunder repr eq ne lt gt le ge iadd isub bases mro wsgi asgi""".split()
)
# How names shorten words, where it is common enough to be sure.
WHOLE = {
    "acct": "account", "acc": "account", "cust": "customer", "trn": "transaction",
    "tran": "transaction", "trans": "transaction", "txn": "transaction", "transact": "transaction", "usr": "user",
    "crd": "card", "stmt": "statement", "emp": "employee", "inv": "invoice",
    "addr": "address", "pwd": "password", "passwd": "password", "amt": "amount",
    "bal": "balance", "msg": "message", "qty": "quantity", "prod": "product",
    "rpt": "report", "accnt": "account", "pymt": "payment",
    "notif": "notification", "perm": "permission", "org": "organization",
}  # fmt: skip
CRAFT -= {"order", "message", "report"}
# What a short word stands for, when the code does not say.
GLOSS = {
    "auth": "Who may come in, and what they may do.",
    "login": "How somebody signs in.",
    "logout": "How somebody signs out.",
}
# Too common in programming to be what a project is about, even with a table for them.
HARD = set(
    """cache data database field file index key log migration name node session setting table
    task test type value version view history status state link line item""".split()
)
# Folders beside the project itself, with code that only shows or tries it.
ASIDE = re.compile(
    r"(^|/)(demos?|examples?|samples?|fixtures?|docs?|vendor|third_party|benchmarks?"
    r"|scripts|templatetags|tests?|testing)/|(^|/)(tests?|conftest)\.\w+$"
)
WEIGHT = {
    "class": 5, "table": 6, "datafile": 3, "endpoint": 3, "file": 3, "module": 0,
    "program": 2, "function": 1, "method": 1, "paragraph": 1, "copybook": 2,
    "common_block": 3, "cics_txn": 1, "jcl_job": 1,
}  # fmt: skip


def singular(word):
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith(("sses", "shes", "ches", "xes")):
        return word[:-2]
    if word.endswith("s") and not word.endswith(("ss", "us", "is", "as")):
        return word[:-1] if len(word) > 3 else word
    return word


def words(text):
    """The words in a name, in order: checkLogin, CHECK-LOGIN and check_login alike."""
    found = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])", text)
    return [WHOLE.get(w, w) for w in (singular(f.lower()) for f in found)]


def plural(n, one, many=""):
    return f"{n:,} {one if n == 1 else many or one + 's'}"


def listed(names, most=0):
    names = list(names)
    if most and len(names) > most:
        names = [*names[:most], f"{len(names) - most} more"]
    if len(names) < 2:
        return "".join(names)
    return f"{', '.join(names[:-1])} and {names[-1]}"


def capital(text):
    # A name such as get_url() stays as it is written.
    if re.match(r"\w*[_(]", text):
        return text
    return text[:1].upper() + text[1:]


def small(text):
    """A sentence as it stands in a list: without its capital, unless it is a name."""
    plain_start = text[1:2].islower() or text.startswith("A ")
    return text[:1].lower() + text[1:] if plain_start else text


def brief(text, most=70):
    """The start of a description, short enough to stand in a list."""
    text = re.split(r"[.:;]\s|\s[*-]\s|\s\w\)\s|\s\(", text.strip().rstrip(".:;"))[0]
    if len(text) <= most:
        return text.strip(" ,")
    cut = text[:most].rpartition(" ")[0]
    # Better to stop where the author paused than in the middle of a thought.
    pause = max(cut.rfind(", "), cut.rfind(" and "), cut.rfind(" that "))
    return cut[:pause] if pause > 25 else cut.rstrip(" ,") + "…"


def tidy(text):
    """A sentence of somebody's description, ready to stand on its own."""
    text = sentences(" ".join(text.split()), 150)
    if text.isupper():
        text = text.lower()
    return capital(text.rstrip(" .:;,-")) + "." if text else ""


# Descriptions ---------------------------------------------------------------


def said_of(g, node, notes):
    """What the author wrote about a piece of code, or nothing."""
    lines = g.sources.get(node.path, "").splitlines()
    if node.lang == "py":
        rows = lines[node.start_line - 1 : node.start_line + 24]
        return tidy(docstring(rows, node.kind == "module"))
    if node.id in notes:
        text = notes[node.id]
        # Mainframe comments shout, or write Every Word With A Capital.
        return tidy(text.lower() if node.lang in ("cbl", "jcl") else text)
    if node.kind == "class" and node.start_line > 1:
        above = []
        for line in reversed(lines[max(0, node.start_line - 14) : node.start_line - 1]):
            text = line.strip()
            if text.startswith("@") or text in ("*/", "/**", "/*", "*"):
                continue
            if not text.startswith(("*", "//", "/*")):
                break
            above.append(re.sub(r"^(///?|/\*+|\*)\s*|\s*\*/$", "", text))
        text = " ".join(t for t in reversed(above) if not t.startswith("@"))
        text = re.sub(r"\{@\w+\s+([^}]*)\}|</?\w+>", r"\1", text)
        if len(re.findall(r"[A-Za-z]{2,}", text)) > 2:
            return tidy(text)
    return ""


def docstring(rows, module=False):
    """The first paragraph of the text at the top of a Python function or class."""
    text = "\n".join(rows if module else rows[heading(rows) :])
    # Only the very first thing in it. Further down is the text of something else.
    found = re.match(r"\s*[rRuU]?(\"\"\"|''')(.*?)(?:\1|\n\s*\n|\Z)", text, re.S)
    return plain(re.sub(r":\w+:", "", found[2])) if found else ""


def heading(rows):
    """How many lines go by before the body: decorators, the name and its arguments."""
    depth, begun = 0, False
    for i, row in enumerate(rows):
        code = row.partition("#")[0].rstrip()
        begun = begun or bool(re.match(r"\s*(async\s+def|def|class)\b", code))
        if begun:
            depth += len(re.findall(r"[(\[{]", code)) - len(re.findall(r"[)\]}]", code))
            if depth <= 0 and code.endswith(":"):
                return i + 1
    return len(rows)


# What it can do -------------------------------------------------------------

DOES = {"GET": "See", "POST": "Send", "PUT": "Change", "PATCH": "Change"}
DOES["DELETE"] = "Remove"


def fixed(address):
    """The parts of an address that are always the same."""
    parts = re.split(r"[/.]", address)
    return [
        p for p in parts
        if re.fullmatch(r"[A-Za-z][\w-]*", p) and not re.fullmatch(r"api|v\d+|www|json", p)
    ]  # fmt: skip


def phrase(entry, runs):
    """What an entry point is for, from its handler's name or its address."""
    verb, _, address = entry.name.partition(" ")
    if entry.kind == "endpoint" and address:
        what = " ".join(
            w for part in fixed(address)[-2:] for w in re.split(r"[-_]", part)
        )
        if len(words(runs.name if runs else "")) > 1:
            return capital(" ".join(words_as_said(runs.name)))
        if what and set(what.lower().split()) & (VERBS | set(GLOSS)):
            # POST /login: the address already says what happens.
            return capital(what.lower())
        return (
            f"{DOES.get(verb, 'Open')} {what.lower()}"
            if what
            else "Open the front page"
        )
    if entry.lang in ("cbl", "jcl"):
        return entry.name
    return capital(" ".join(words_as_said(entry.name)))


def words_as_said(name):
    return [f.lower() for f in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])", name)]


def abilities(g, entries, leads, notes):
    def handler(entry):
        # A batch job runs steps, and only those name a program.
        near = list(leads.get(entry.id, ()))
        for n in near + [m for n in near for m in leads.get(n.id, ())]:
            if n.kind in CALLABLE:
                return n
        return None

    found = {}
    for e in sorted(entries, key=lambda e: (e.name.startswith("GET"), e.id)):
        runs = handler(e) if e.kind not in CALLABLE else e
        text = said_of(g, runs, notes) if runs else ""
        # One handler often shows a form and takes what was filled in.
        found.setdefault(runs.id if runs else e.id, (e, runs, text))
    found = list(found.values())
    if len(found) <= 6:
        return [
            Ability(title=phrase(e, runs), text=text or place(e), id=e.id)
            for e, runs, text in found
        ]
    groups = defaultdict(list)
    for e, runs, text in found:
        groups[area(e)].append((e, runs, text))
    order = {"endpoint": 0, "cics_txn": 0, "jcl_job": 1, "program": 1}
    ranked = sorted(
        groups.items(),
        key=lambda kv: (order.get(kv[1][0][0].kind, 2), -len(kv[1]), kv[0]),
    )
    result = []
    for name, members in ranked[:6]:
        # Those with a description of their own tell the most.
        members.sort(key=lambda m: (not m[2], m[0].kind != "endpoint", m[0].id))
        said = [brief(m[2]) or phrase(m[0], m[1]) for m in members]
        said = [*dict.fromkeys(small(s) for s in said if s)]
        what = KIND.get(members[0][0].kind, ("entry point", "entry points"))
        text = f"{plural(len(members), *what)}, such as: {'; '.join(said[:3])}."
        if len(members) == 1:
            entry, runs, text = members[0]
            name, text = phrase(entry, runs), text or place(entry)
        result.append(Ability(title=name, text=text, id=members[0][0].id))
    return result


KIND = {
    "endpoint": ("page or API", "pages and APIs"),
    "cics_txn": ("screen", "screens"),
    "jcl_job": ("batch job", "batch jobs"),
    "program": ("program", "programs"),
    "function": ("command", "commands"),
    "method": ("command", "commands"),
}


def place(entry):
    kind = KIND.get(entry.kind, ("entry point",))[0]
    return f"{capital(kind)} {entry.name}, in {entry.path.rpartition('/')[2]}."


def area(entry):
    if entry.kind == "endpoint":
        parts = fixed(entry.name.partition(" ")[2])
        return (
            capital(parts[0].replace("-", " ").replace("_", " "))
            if parts
            else "Front page"
        )
    if entry.kind in ("cics_txn", "jcl_job", "program"):
        return {"cics_txn": "Screens", "jcl_job": "Batch jobs"}.get(
            entry.kind, "Programs"
        )
    folder = entry.path.rpartition("/")[0].rpartition("/")[2]
    return f"Commands in {folder}" if folder else "Commands"


# The ideas ------------------------------------------------------------------


def ideas(g, own, notes, most=6):
    """The things a project is about: the words that its classes, tables, files and
    functions are named after, apart from the words of programming."""
    score = Counter()
    files = defaultdict(set)
    holders = defaultdict(list)
    beside = defaultdict(Counter)
    seen = Counter()
    # What has a table of its own is a thing the project keeps, whatever it is called.
    kept = {w[-1] for n in own if n.kind == "table" and (w := words(n.name))} - HARD
    spoken = {w for i, text in notes.items() for w in words(text)}
    for n in own:
        if n.kind not in WEIGHT:
            continue
        name = n.name.partition(" ")[2] if n.kind == "endpoint" else n.name
        if n.kind in ("file", "datafile"):
            name = n.name.partition(".")[0]
        found = words(name)
        if n.lang in ("cbl", "jcl"):
            # Mainframe names are too short to read, so only the words in them that a
            # description uses as well are taken, and the descriptions themselves.
            found = [w for w in found if w in spoken] + words(notes.get(n.id, ""))
        for i, w in enumerate(found):
            if w in CRAFT and w not in kept:
                continue
            if len(w) < 3 or not re.search(r"[aeiouy]", w):
                continue
            if w in found[:i]:
                continue
            score[w] += WEIGHT[n.kind]
            files[w].add(n.path)
            holders[w].append(n)
            seen[w] += 1
            for other in found[max(0, i - 1) : i + 2]:
                if other != w and other not in CRAFT - kept and len(other) > 2:
                    beside[w][other] += 1
    own_name = set(words(g.name))
    total = len({n.path for n in own if n.path}) or 1

    def rank(w):
        spread = len(files[w]) ** 0.5
        # The project's own name is on everything and explains nothing.
        return score[w] * spread * (0.2 if w in own_name and total > 12 else 1)

    chosen = []
    taken = set()
    for w in sorted(score, key=lambda w: (-rank(w), w)):
        if w in taken or (seen[w] < 2 and total > 3):
            continue
        home = at_home(w, holders[w])
        if home is None:
            continue
        title = w
        pair, times = next(iter(beside[w].most_common(1)), ("", 0))
        if (
            pair
            and times >= 0.75 * seen[w]
            and times >= 0.75 * seen[pair]
            and times > 1
        ):
            # Two words that are always together are one idea: audit log, tax rate.
            order = words(home.name)
            if pair in order and w in order:
                title = " ".join(sorted((w, pair), key=order.index))
                taken.add(pair)
        taken.add(w)
        text = explained(g, w, home, holders[w], notes)
        chosen.append(
            Idea(name=capital(title), text=text, id=home.id, files=len(files[w]))
        )
        if len(chosen) == most:
            break
    return chosen


def library(g, own, entries):
    """The folder of a project that is made to be used by other code, or nothing.

    Its words are those of programming, so its parts say more than its words."""
    name = g.name.lower().replace("-", "_")
    # Its folder may also have been opened by itself, and is then the whole project.
    home = next(
        (
            at
            for at in (f"{name}/", f"src/{name}/", "")
            if f"{at}__init__.py" in g.sources
        ),
        None,
    )
    files = sum(n.kind == "file" for n in own)
    work = sum(e.kind not in ("function", "method") for e in entries)
    return home if work < 0.05 * files else None


def parts_of(g, own, home, notes, most=6):
    """The ideas of a library: its folders, or its classes when it has few of those."""
    here = {n.id for n in own if n.path.startswith(home)}
    used = defaultdict(set)
    for e in g.edges:
        a, b = g.nodes[e.src], g.nodes[e.dst]
        if e.dst in here and b.kind == "class" and a.id in here and a.path != b.path:
            used[e.dst].add(a.path)
    classes = [
        g.nodes[i]
        for i in sorted(used, key=lambda i: (-len(used[i]), i))
        if not re.search(r"^_|(Error|Warning|Exception|Mixin)$|\d", g.nodes[i].name)
    ]
    folders = defaultdict(list)
    for n in own:
        if n.id in here and n.kind == "file":
            folder, _, rest = n.path[len(home) :].partition("/")
            if rest and folder not in PLAIN:
                folders[folder].append(n)
    size = {
        f: sum(len(g.sources.get(n.path, "").splitlines()) for n in members)
        for f, members in folders.items()
    }
    found = []
    if len(folders) >= 5:
        for folder in sorted(folders, key=lambda f: (-size[f], f))[:most]:
            top = f"{home}{folder}/"
            names = [c.name for c in classes if c.path.startswith(top)]
            text = f"{plural(len(folders[folder]), 'file')} in {top[:-1]}."
            if names:
                text += f" Much used from it: {listed(names[:3])}."
            first = min(folders[folder], key=lambda n: (n.path.count("/"), n.path))
            one = next((c for c in classes if c.path.startswith(top)), first)
            name = FOLDERS.get(folder) or capital(folder.replace("_", " "))
            found.append(
                Idea(name=name, text=text, id=one.id, files=len(folders[folder]))
            )
        return found
    for c in classes[:most]:
        said = said_of(g, c, notes)
        many = f"Used by {plural(len(used[c.id]), 'other file')}."
        text = f"{brief(said, 150)}. {many}" if said else many
        found.append(Idea(name=c.name, text=text, id=c.id, files=len(used[c.id])))
    return found


# Folders that every library has, and that say nothing about it.
FOLDERS = {"db": "Database", "http": "HTTP", "api": "API", "cli": "Command line"}
PLAIN = {"utils", "util", "conf", "core", "common", "helpers", "compat", "internal"}


def at_home(word, holders):
    """The code that stands for an idea: a class or table of that name if there is one."""
    order = ("class", "table", "datafile", "copybook", "program", "file", "function",
             "method", "paragraph", "endpoint", "common_block")  # fmt: skip

    def far(n):
        found = words(n.name.partition(".")[0] if n.kind == "file" else n.name)
        extra = len(set(found) - {word})
        return (word not in found, extra if extra < 2 else 2, order.index(n.kind))

    able = [n for n in holders if n.kind in order]
    return min(able, key=lambda n: (*far(n), n.path.count("/"), n.id), default=None)


def explained(g, word, home, holders, notes):
    said = said_of(g, home, notes) or GLOSS.get(word, "")
    if len(said) > 170:
        said = capital(brief(said, 150)) + "."
    parts = [said] if said else []
    actions = Counter()
    for n in holders:
        if n.kind in ("function", "method"):
            found = words_as_said(n.name)
            if (
                len(found) in (2, 3)
                and singular(found[-1]) == word
                and found[0] in VERBS
            ):
                actions[found[0]] += 1
    if home.kind == "class":
        for n in g.nodes.values():
            if n.parent_id == home.id and n.kind == "method" and len(actions) < 6:
                found = words_as_said(n.name)
                if found and found[0] in VERBS and not n.name.startswith("_"):
                    actions[" ".join(found[:3])] += 1
    if len(actions) == 1 and next(iter(actions)) in DOUBTFUL:
        actions.clear()
    kept = [n.name for n in holders if n.kind in STORES]
    if home.lang in ("cbl", "jcl"):
        # The programs that work with it say what happens to it.
        told = [brief(said_of(g, n, notes), 60) for n in holders if n.kind == "program"]
        # A description that comes to it late is about something else.
        told = [small(t) for t in told if word in words(t)[:5]]
        told = sorted(dict.fromkeys(told), key=lambda t: (t.endswith("…"), len(t)))
        if told:
            parts = [f"In its programs: {'; '.join(told[:3])}."]
    if actions:
        most = [a for a, _ in actions.most_common(4)]
        parts.append(f"The code can {listed(most)} it.") if all(
            " " not in a for a in most
        ) else parts.append(f"It can {listed(most)}.")
    if kept and len(parts) < 2:
        parts.append(f"Kept in {listed(sorted(set(kept)), 2)}.")
    if len(parts) < 2 and home.path:
        inside = [
            n
            for n in g.nodes.values()
            if n.path == home.path and n.kind in CALLABLE and not n.name.startswith("_")
        ]
        inside.sort(key=lambda n: (-n.metrics.fan_in, n.start_line))
        where = home.path.rpartition("/")[2]
        does = [" ".join(words_as_said(n.name)) for n in inside[:3]]
        if home.kind == "file" and does and home.lang not in ("cbl", "jcl"):
            parts.append(f"The code for it is in {where}: {listed(does)}.")
        elif not parts:
            parts.append(f"The code for it is in {where}.")
    spread = len({n.path for n in holders if n.path})
    if len(parts) < 2 and len(" ".join(parts)) < 45 and spread > 1:
        parts.append(f"It comes up in {spread} files.")
    return " ".join(parts[:2]) or f"Named in {plural(len(holders), 'place')}."


# These are things as often as actions: change_impact changes nothing.
DOUBTFUL = set(
    """change charge claim issue list lock log mail mark order place plan post process
    query release report share show store transfer trigger view""".split()
)


VERBS = set(
    """accept activate add adjust allocate approve archive assign authorize book build calculate
    cancel capture change charge check claim clear close collect compute confirm convert copy
    count create credit debit decline delete deliver deny deposit detect disable draw edit
    enable estimate expire export fetch fill find finish generate grant import insert invite
    issue join list load lock log mail make mark merge migrate move notify open order parse
    pause pay place plan post print process publish query read rebuild receive record refund
    register reject release remove rename render renew repair report reserve reset resolve
    restore resume return review revoke rotate run save schedule search see sell send share
    show sign start stop store submit sum suspend track transfer trigger unlock update upload
    validate verify view void withdraw write""".split()
)


# The way through ------------------------------------------------------------


def journey(g, entries, leads, access, notes):
    """The way of one piece of work, from where it arrives to where its data is kept."""
    best = []
    order = {"endpoint": 0, "cics_txn": 1, "jcl_job": 2, "program": 2}
    ranked = sorted(
        entries,
        key=lambda e: (
            order.get(e.kind, 3),
            not e.name.startswith(("POST", "PUT")),
            e.id,
        ),
    )
    for entry in ranked[:80]:
        path = to_store(entry.id, leads, access)
        if path and value(path, access) > value(best, access):
            best = path
    steps = []
    for i, key in enumerate(best):
        n = g.nodes[key]
        text = said_of(g, n, notes) if n.kind in CALLABLE else ""
        if i == 0:
            kind = KIND.get(n.kind, ("entry point",))[0]
            text = f"Work arrives here. It is a {kind}."
        elif n.kind in STORES:
            verb = "saved" if access[best[i - 1]].get(key) else "read"
            text = f"The data is {verb} here."
        elif not text:
            checks = len(rules_in(g, n)) if n.kind != "program" else 0
            text = f"Applies {plural(checks, 'rule')}." if checks else "Passes it on."
        steps.append(Leg(id=key, name=n.name, text=text))
    return steps


def value(path, access):
    """A way that ends in a write and passes three to five places tells the most."""
    if not path:
        return -1
    writes = bool(access[path[-2]].get(path[-1])) if len(path) > 1 else False
    return 10 * writes + 5 - abs(len(path) - 5)


def to_store(start, leads, access):
    came = {start: ""}
    todo = deque([start])
    first_read = None
    while todo and len(came) < 400:
        at = todo.popleft()
        stores = access.get(at, {})
        for store in sorted(stores, key=lambda s: (not stores[s], s)):
            path = [store]
            back = at
            while back:
                path.append(back)
                back = came[back]
            if stores[store]:
                return path[::-1]
            first_read = first_read or path[::-1]
        for n in leads.get(at, ()):
            if n.id not in came:
                came[n.id] = at
                todo.append(n.id)
    return first_read


# All of it ------------------------------------------------------------------


def shape_of(g, own, entries, stores):
    lines = Counter()
    for path, source in g.sources.items():
        lines[path.rpartition(".")[2].lower()] += len(source.splitlines())
    spoken = Counter()
    for n in own:
        if n.kind == "file" and n.lang in LANGUAGES:
            spoken[LANGUAGES[n.lang]] += len(g.sources.get(n.path, "").splitlines())
    total = sum(spoken.values()) or 1
    main = [k for k, v in spoken.most_common() if v >= 0.05 * total][:3]
    parts = [
        f"It is {plural(len(g.sources), 'file')} of {listed(main) or 'code'}, about "
        f"{sum(lines.values()):,} lines."
    ]
    if entries:
        parts.append(f"Work arrives in {plural(len(entries), 'place')}.")
    if stores:
        kinds = Counter(g.nodes[s].kind == "table" for s in stores)
        kept = [plural(kinds[True], "table")] if kinds[True] else []
        kept += [plural(kinds[False], "data file")] if kinds[False] else []
        parts.append(f"Data is kept in {listed(kept)}.")
    return " ".join(parts)


def own_code(g):
    """The project itself, without its tests and without what only shows or tries it."""
    own = [n for n in g.nodes.values() if n.layer != "test"]
    files = [n for n in own if n.kind == "file"]
    main = [n for n in files if not ASIDE.search(n.path)]
    if len(main) >= max(3, 0.1 * len(files)):
        own = [n for n in own if not n.path or not ASIDE.search(n.path)]
    return own


def gist(g, about="", source="") -> Gist:
    """`about` is what is known of the project from elsewhere, such as for a sample."""
    from ..assistant.topics import described

    notes = described(g)
    own = own_code(g)
    ids = {n.id for n in own}
    leads = defaultdict(list)
    access = defaultdict(dict)
    for e in g.edges:
        if e.src not in ids or e.dst not in ids:
            continue
        b = g.nodes[e.dst]
        if e.kind in RUNS and b.path:
            leads[e.src].append(b)
        elif e.kind in ("READS", "WRITES") and b.kind in STORES:
            if g.nodes[e.src].kind != "jcl_step":
                access[e.src][e.dst] = access[e.src].get(e.dst) or e.kind == "WRITES"
    for n in own:
        if n.kind == "paragraph" and n.parent_id:
            leads[n.parent_id].append(n)
    entries = [n for n in own if n.is_entry_point]
    stores = {s for kept in access.values() for s in kept}
    home = library(g, own, entries)
    found = parts_of(g, own, home, notes) if home is not None else ideas(g, own, notes)
    said = opening(g.readme)
    if said:
        about, source = said, g.readme_path
    elif not about:
        about = composed(g, entries, stores, found)
    return Gist(
        about=about,
        source=source,
        shape=shape_of(g, own, entries, stores),
        does=abilities(g, entries, leads, notes),
        ideas=found,
        journey=journey(g, entries, leads, access, notes),
        tools=tools(g, ids),
    )


def composed(g, entries, stores, found):
    """The opening for a project that does not introduce itself."""
    kinds = Counter(e.kind for e in entries)
    what = (
        "a web service" if kinds["endpoint"]
        else "a mainframe system" if kinds["cics_txn"] or kinds["jcl_job"]
        else "a program" if entries
        else "a library"
    )  # fmt: skip
    names = [i.name.lower() for i in found[:4]]
    text = f"{g.name} is {what}"
    if names:
        text += f" about {listed(names)}"
    text += "."
    if stores:
        kept = sorted(g.nodes[s].name for s in stores)
        text += f" It keeps its data in {listed(kept, 3)}."
    return text


def tools(g, ids):
    """The well-known libraries and systems that the project itself uses."""
    names = Counter()
    for e in g.edges:
        n = g.nodes[e.dst]
        if e.src in ids and not n.path and n.kind not in STORES:
            for part in {*re.split(r"[./:@\s#]", f"{n.name}.{n.qualname}".lower())}:
                if part in TOOLS:
                    names[part] += 1
    own = set(words(g.name)) | {g.name.lower()}
    found = {}
    for part, _ in names.most_common():
        if part not in own:
            name, text = TOOLS[part]
            found.setdefault(name, Tool(name=name, text=capital(text) + "."))
    return list(found.values())[:6]


def project(g) -> Gist:
    """The gist of a stored project. What comes with CodeAtlas has a description."""
    from ..indexing.past import PREFIX, origin
    from ..indexing.samples import SAMPLES

    sample = SAMPLES.get(origin(g).removeprefix(PREFIX))
    return gist(g, f"{sample.title}. {sample.about}" if sample else "")

"""One statement tree for every language, so flow views do not care about syntax.

Each supported language lowers a procedure to a list of Stmt. The control-flow and
business-process diagrams are then generated from that shared shape.
"""

import ast
import re
from dataclasses import dataclass, field
from functools import lru_cache

from ..adapters import cobol, fortran, java


@dataclass
class Stmt:
    line: int
    text: str
    kind: str = "plain"  # if, loop, switch, try, block, return, raise, break, continue
    name: str = "Statement"
    col: int = 0
    end: int = 0
    branches: list = field(default_factory=list)  # [(label, [Stmt])]

    def __post_init__(self):
        self.end = self.end or self.line


def catches_all(label):
    """Whether a switch branch takes every value the others leave."""
    return bool(
        re.fullmatch(r"(?:.*,\s*|case\s+)?default|when\s+other|_", label.strip(), re.I)
    )


# Python ---------------------------------------------------------------------


# Looking through a whole project asks for every function of a file in turn.
@lru_cache(maxsize=8)
def python_file(source):
    """The lines of a file, and its functions by the line they start on."""
    functions = {}
    for s in ast.walk(ast.parse(source)):
        if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions.setdefault(s.lineno, s)
    return source.splitlines(), functions


def python(source, start):
    lines, functions = python_file(source)
    func = functions.get(start)
    if not func:
        return []

    def wording(s):
        """The statement on one line; for a block, only the line that opens it."""
        first = lines[s.lineno - 1].strip()
        head = getattr(s, "test", None) or getattr(s, "iter", None)
        end = (head or s).end_lineno
        if end == s.lineno or hasattr(s, "body") and not head:
            return first
        if isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant):
            return first  # a comment written as text
        if not head:
            return ast.unparse(s)
        word = re.match(r"(async\s+)?\w+", first)[0]
        over = f" {ast.unparse(s.target)} in" if hasattr(s, "target") else ""
        return f"{word}{over} {ast.unparse(head)}:"

    def convert(stmts):
        result = []
        for s in stmts:
            st = Stmt(
                s.lineno,
                wording(s),
                name=type(s).__name__,
                col=s.col_offset,
                end=s.end_lineno,
            )
            if isinstance(s, ast.If):
                st.kind = "if"
                st.branches = [("true", convert(s.body)), ("false", convert(s.orelse))]
            elif isinstance(s, (ast.For, ast.AsyncFor, ast.While)):
                st.kind = "loop"
                st.branches = [
                    ("iterate", convert(s.body)),
                    ("done", convert(s.orelse)),
                ]
            elif isinstance(s, ast.Try):
                st.kind = "try"
                st.branches = [("try", convert(s.body)), ("else", convert(s.orelse))]
                st.branches += [
                    (
                        ast.unparse(h.type) if h.type else "except",
                        convert(h.body),
                    )
                    for h in s.handlers
                ]
                st.branches.append(("finally", convert(s.finalbody)))
            elif isinstance(s, (ast.With, ast.AsyncWith)):
                st.kind = "block"
                st.branches = [("", convert(s.body))]
            elif isinstance(s, ast.Match):
                st.kind = "switch"
                st.branches = [
                    (ast.unparse(c.pattern), convert(c.body)) for c in s.cases
                ]
            elif isinstance(s, (ast.Break, ast.Continue, ast.Return, ast.Raise)):
                st.kind = type(s).__name__.lower()
            result.append(st)
        return result

    return convert(func.body)


# Java -----------------------------------------------------------------------


def java_statements(source, start, end):
    text = java.clean(source)
    offsets = [0] + [m.end() for m in re.finditer("\n", source)]
    begin = offsets[start - 1]
    limit = offsets[end] if end < len(offsets) else len(source)
    brace = begin
    while brace < limit and text[brace] != "{":
        brace = java.closing(text, brace) + 1 if text[brace] == "(" else brace + 1
    if brace >= limit:
        return []
    close = java.closing(text, brace)

    def line_of(i):
        return source.count("\n", 0, i) + 1

    def skip(i):
        while i < len(text) and text[i].isspace():
            i += 1
        return i

    def label(a, b):
        return " ".join(source[a:b].split())

    def body(i, stop):
        """Parse the single statement or braced block starting at i."""
        i = skip(i)
        if text[i : i + 1] == "{":
            last = java.closing(text, i)
            return sequence(i + 1, last), last + 1
        item, after = statement(i, stop)
        return ([item] if item else []), after

    def statement(i, stop):
        # A label such as `outer: for (…)` names the loop that follows it.
        named = re.match(r"\w+\s*:\s*(?=(?:for|while|do)\b)", text[i:stop])
        i += named.end() if named else 0
        word = re.match(r"[A-Za-z_]\w*", text[i:stop])
        word = word[0] if word else ""
        line = line_of(i)
        if word in ("if", "for", "while", "switch", "synchronized"):
            paren = text.index("(", i)
            last = java.closing(text, paren)
            head = label(i, last + 1)
            if word == "switch":
                brace_at = text.index("{", last)
                done = java.closing(text, brace_at)
                cases = []
                marks = list(
                    re.finditer(
                        r"\b(case\b[^:{}]*?|default)\s*(?::(?!:)|->)",
                        text[brace_at + 1 : done],
                    )
                )
                for n, m in enumerate(marks):
                    a = brace_at + 1 + m.end()
                    b = (
                        brace_at + 1 + marks[n + 1].start()
                        if n + 1 < len(marks)
                        else done
                    )
                    cases.append(
                        (
                            label(brace_at + 1 + m.start(1), brace_at + 1 + m.end(1)),
                            sequence(a, b),
                        )
                    )
                return Stmt(
                    line, head, "switch", "Switch", end=line_of(done), branches=cases
                ), done + 1
            inner, after = body(last + 1, stop)
            if word == "if":
                otherwise = []
                following = skip(after)
                if re.match(r"else\b", text[following : following + 5]):
                    otherwise, after = body(following + 4, stop)
                return Stmt(
                    line,
                    head,
                    "if",
                    "If",
                    end=line_of(after - 1),
                    branches=[("true", inner), ("false", otherwise)],
                ), after
            kind = "block" if word == "synchronized" else "loop"
            return Stmt(
                line,
                head,
                kind,
                word.title(),
                end=line_of(after - 1),
                branches=[("iterate" if kind == "loop" else "", inner)],
            ), after
        if word == "do":
            inner, after = body(i + 2, stop)
            done = text.find(";", java.closing(text, text.index("(", after)))
            return Stmt(
                line,
                "do … " + label(after, done),
                "loop",
                "Do",
                end=line_of(done),
                branches=[("iterate", inner)],
            ), done + 1
        if word == "try":
            a = skip(i + 3)
            if text[a] == "(":
                a = skip(java.closing(text, a) + 1)
            done = java.closing(text, a)
            branches = [("try", sequence(a + 1, done))]
            after = done + 1
            while True:
                j = skip(after)
                extra = re.match(r"(catch|finally)\b", text[j : j + 8])
                if not extra:
                    break
                k = skip(j + len(extra[1]))
                name = "finally"
                if extra[1] == "catch":
                    last = java.closing(text, k)
                    name = label(k + 1, last).rsplit(" ", 1)[0]
                    k = skip(last + 1)
                last = java.closing(text, k)
                branches.append((name, sequence(k + 1, last)))
                after = last + 1
            return Stmt(
                line, "try", "try", "Try", end=line_of(after - 1), branches=branches
            ), after
        if text[i] == "{":
            last = java.closing(text, i)
            return Stmt(
                line,
                "{ … }",
                "block",
                "Block",
                end=line_of(last),
                branches=[("", sequence(i + 1, last))],
            ), last + 1
        j = i
        while j < stop and text[j] != ";":
            j = java.closing(text, j) + 1 if text[j] in "({[" else j + 1
        kinds = {
            "return": "return",
            "throw": "raise",
            "break": "break",
            "continue": "continue",
        }
        names = {"return": "Return", "throw": "Raise"}
        value = label(i, j + 1)
        if not value.strip(";"):
            return None, j + 1
        return Stmt(
            line,
            value,
            kinds.get(word, "plain"),
            names.get(word, "Statement"),
            end=line_of(j),
        ), j + 1

    def sequence(i, stop):
        result = []
        while True:
            i = skip(i)
            if i >= stop:
                return result
            item, i = statement(i, stop)
            if item:
                result.append(item)

    try:
        return sequence(brace + 1, close)
    except (ValueError, IndexError, RecursionError):
        return []


# Fortran --------------------------------------------------------------------


def fortran_statements(source, path, start):
    unit = next((u for u in fortran.units(source, path) if u["start"] == start), None)
    if not unit:
        return []
    items = [(fortran.lower(c), c, a, b) for c, a, b in unit["lines"]]
    position = 0

    def condition(low):
        """Split `if (cond) rest` at the parenthesis that closes the condition."""
        paren = low.index("(")
        last = java.closing(low, paren)
        return paren, last

    def until(*stops):
        nonlocal position
        result = []
        while position < len(items):
            low, code, line, last = items[position]
            if any(re.match(s, low) for s in stops):
                return result
            position += 1
            if (
                re.match(
                    r"(?:implicit|use\b|integer|real|logical|complex|character|double precision|type\s*\(|type\s*::|common|dimension|parameter|data\b|save\b|external|contains$|format)",
                    low,
                )
                or "::" in low
            ):
                continue
            if re.match(r"(?:\w+\s*:\s*)?if\s*\(.*\)\s*then$", low):
                result.append(branch(low, code, line))
            elif re.match(r"if\s*\(", low):
                _, close = condition(low)
                rest = low[close + 1 :].strip()
                inner = simple(rest, code[close + 1 :].strip(), line, last)
                result.append(
                    Stmt(
                        line,
                        code[: close + 1],
                        "if",
                        "If",
                        end=last,
                        branches=[("true", [inner]), ("false", [])],
                    )
                )
            elif re.match(r"(?:\w+\s*:\s*)?do\b", low):
                label = re.match(r"do\s+(\d+)", low)
                if label:
                    inner = until(rf"{label[1]}\s")
                else:
                    inner = until(r"end\s*do\b")
                end = items[position][3] if position < len(items) else last
                position += 1
                result.append(
                    Stmt(
                        line, code, "loop", "Do", end=end, branches=[("iterate", inner)]
                    )
                )
            elif re.match(r"select\s*(case|type)", low):
                cases = []
                until(r"case\b", r"end\s*select")
                while position < len(items) and re.match(r"case\b", items[position][0]):
                    head = items[position][1]
                    position += 1
                    cases.append((head, until(r"case\b", r"end\s*select")))
                end = items[position][3] if position < len(items) else last
                position += 1
                result.append(
                    Stmt(line, code, "switch", "Switch", end=end, branches=cases)
                )
            else:
                result.append(simple(low, code, line, last))
        return result

    def branch(low, code, line):
        nonlocal position
        stops = (r"else\b", r"elseif\b", r"end\s*if\b")
        yes = until(*stops)
        no = []
        end = line
        if position < len(items):
            next_low, next_code, next_line, end = items[position]
            position += 1
            if re.match(r"else\s*if\s*\(", next_low):
                nested = re.sub(r"^else\s*", "", next_code, flags=re.I)
                no = [branch(re.sub(r"^else\s*", "", next_low), nested, next_line)]
                end = no[0].end
            elif next_low.startswith("else"):
                no = until(r"end\s*if\b")
                if position < len(items):
                    end = items[position][3]
                    position += 1
        return Stmt(
            line,
            re.sub(r"\s*then$", "", code, flags=re.I),
            "if",
            "If",
            end=end,
            branches=[("true", yes), ("false", no)],
        )

    def simple(low, code, line, last):
        kind, name = "plain", "Statement"
        if re.match(r"error\s+stop\b", low):
            kind, name = "raise", "Raise"
        elif re.match(r"(?:return|stop)\b", low):
            kind, name = "return", "Return"
        elif re.match(r"exit\b", low):
            kind = "break"
        elif re.match(r"cycle\b", low):
            kind = "continue"
        return Stmt(line, code, kind, name, end=last)

    return until()


# COBOL ----------------------------------------------------------------------

VERBS = (
    "ACCEPT ADD ALTER CALL CANCEL CLOSE COMPUTE CONTINUE DELETE DISPLAY DIVIDE ELSE "
    "END-EVALUATE END-IF END-PERFORM EVALUATE EXIT GO GOBACK IF INITIALIZE INSPECT MERGE "
    "MOVE MULTIPLY OPEN PERFORM READ RELEASE RETURN REWRITE SEARCH SET SORT START STOP "
    "STRING SUBTRACT UNSTRING WHEN WRITE EXEC"
).split()


def cobol_statements(source, start, end):
    """Statements of one paragraph: verbs open a statement, other lines continue it."""
    items = []
    sql = False
    for code, line in cobol.normalize(source):
        if not start < line <= end:
            continue
        word = code.split()[0].rstrip(".")
        if sql or (word not in VERBS and items and not items[-1][0].endswith(".")):
            old, first, _ = items[-1]
            items[-1] = (old + " " + code, first, line)
        else:
            items.append((code, line, line))
        if code.startswith("EXEC"):
            sql = True
        if "END-EXEC" in code:
            sql = False
    position = 0

    def block(*stops):
        nonlocal position
        result = []
        while position < len(items):
            code, line, last = items[position]
            word = code.split()[0].rstrip(".")
            if word in stops:
                return result
            position += 1
            sentence = code.endswith(".")
            text = code.rstrip(".")
            if word == "IF":
                yes = block("ELSE", "END-IF", ".")
                no = []
                if position < len(items) and items[position][0].startswith("ELSE"):
                    position += 1
                    no = block("END-IF", ".")
                if position < len(items) and items[position][0].startswith("END-IF"):
                    last = items[position][2]
                    position += 1
                result.append(
                    Stmt(
                        line,
                        text,
                        "if",
                        "IF",
                        end=last,
                        branches=[("true", yes), ("false", no)],
                    )
                )
            elif word == "EVALUATE":
                cases = []
                block("WHEN", "END-EVALUATE")
                while position < len(items) and items[position][0].startswith("WHEN"):
                    head = items[position][0]
                    position += 1
                    cases.append((head, block("WHEN", "END-EVALUATE")))
                if position < len(items):
                    last = items[position][2]
                    position += 1
                result.append(
                    Stmt(line, text, "switch", "EVALUATE", end=last, branches=cases)
                )
            elif word == "PERFORM" and re.match(
                r"PERFORM(\s+(UNTIL|VARYING|WITH)\b.*|\s+\S+\s+TIMES)?$", text
            ):
                inner = block("END-PERFORM")
                if position < len(items):
                    last = items[position][2]
                    position += 1
                result.append(
                    Stmt(
                        line,
                        text,
                        "loop",
                        "PERFORM",
                        end=last,
                        branches=[("repeat", inner)],
                    )
                )
            else:
                kind = (
                    "return"
                    if word == "GOBACK" or text.startswith("STOP RUN")
                    else "plain"
                )
                result.append(Stmt(line, text, kind, word, end=last))
            # A period closes every open conditional.
            if sentence and "." in stops:
                return result
        return result

    return block()


# Dispatch -------------------------------------------------------------------


def procedure(g, node):
    """The node whose statements represent `node`, e.g. an endpoint's handler."""
    for _ in range(4):
        if node.kind in {"function", "method", "paragraph"}:
            return node
        if node.kind == "program" and node.lang == "f":
            return node
        if node.kind in {"endpoint", "cics_txn", "jcl_step", "jcl_job"}:
            wanted = {"endpoint": "ROUTES_TO"}.get(node.kind, "EXECUTES")
            sources = {node.id}
            if node.kind == "jcl_job":
                sources = {n.id for n in g.nodes.values() if n.parent_id == node.id}
            target = next(
                (
                    g.nodes[e.dst]
                    for e in g.edges
                    if e.kind == wanted and e.src in sources and g.nodes[e.dst].path
                ),
                None,
            )
        elif node.kind == "program":
            target = min(
                (
                    n
                    for n in g.nodes.values()
                    if n.parent_id == node.id and n.kind == "paragraph"
                ),
                key=lambda n: n.start_line,
                default=None,
            )
        else:
            return None
        if not target:
            return None
        node = target
    return None


def statements(g, node):
    source = g.sources.get(node.path)
    if source is None:
        return []
    if node.lang == "py":
        return python(source, node.start_line)
    if node.lang == "java":
        return java_statements(source, node.start_line, node.end_line)
    if node.lang in ("ts", "sol") and node.kind in ("function", "method"):
        from .braced import script_statements, solidity_statements

        if node.lang == "ts":
            return script_statements(source, node)
        own = {n.name for n in g.nodes.values() if n.lang == "sol" and n.path}
        return solidity_statements(source, node, own)
    if node.lang == "f":
        return fortran_statements(source, node.path, node.start_line)
    if node.lang == "cbl" and node.kind == "paragraph":
        return cobol_statements(source, node.start_line, node.end_line)
    return []

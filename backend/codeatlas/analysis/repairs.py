"""Corrected code for a draft: how it is shown, and the repair that needs no model.

A repair is only a suggestion. It is worked out on a copy of the draft, and the reader
decides whether it goes into the editor. The one that is made here puts back what the
edit took away around a syntax error, because the text before the edit could be parsed.
"""

import ast
import builtins
import re
import symtable
from difflib import SequenceMatcher

from pydantic import BaseModel, Field

from ..indexing.modules import SCRIPTS
from . import meaning
from .intel import some

AROUND, MOST_ROWS = 2, 120
DECLARED = re.compile(r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)")
QUOTED = re.compile(r"\"[^\"]*\"|'[^']*'|//.*")


class Row(BaseModel):
    """One line of a repair: kept, taken out, put in, or a gap between two places."""

    kind: str  # same, out, in or gap
    line: int = 0  # in the draft for what is taken out, else in the corrected file
    text: str = ""


class Mended(BaseModel):
    """One file as it would be with the repair."""

    path: str
    text: str
    rows: list[Row]
    # Whether this is the text of the project again, without any edit.
    original: bool = False


class Repair(BaseModel):
    title: str
    why: str = ""
    files: list[Mended]
    # Whether the model would take this one first.
    best: bool = False
    # What the parsers and the check of all uses still find. Empty if it holds up.
    left: list[str] = Field(default_factory=list)


def shown(before, after):
    """What a repair does to a file, with a few lines around each place."""
    a, b = before.splitlines(), after.splitlines()
    rows = []
    for group in SequenceMatcher(None, a, b, False).get_grouped_opcodes(AROUND):
        if rows:
            rows.append(Row(kind="gap"))
        for tag, i1, i2, j1, j2 in group:
            if tag == "equal":
                rows += [Row(kind="same", line=n + 1, text=b[n]) for n in range(j1, j2)]
                continue
            rows += [Row(kind="out", line=n + 1, text=a[n]) for n in range(i1, i2)]
            rows += [Row(kind="in", line=n + 1, text=b[n]) for n in range(j1, j2)]
    return rows[:MOST_ROWS]


def mended(g, texts, path, text):
    """A file of a repair, beside the draft that the reader has now."""
    return Mended(
        path=path,
        text=text,
        rows=shown(texts.get(path, g.sources[path]), text),
        original=text == g.sources[path],
    )


def unbound(text):
    """Names that a Python file reads and nothing in it sets, with their first line."""
    tree = ast.parse(text)
    set_, read = set(dir(builtins)) | {"__file__", "__path__"}, {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Name):
            if isinstance(n.ctx, ast.Load):
                read[n.id] = min(n.lineno, read.get(n.id, n.lineno))
            else:
                set_.add(n.id)
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            set_.add(n.name)
        elif isinstance(n, ast.arg):
            set_.add(n.arg)
        elif isinstance(n, ast.alias):
            if n.name == "*":
                return {}
            set_.add(n.asname or n.name.partition(".")[0])
        elif isinstance(n, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)):
            set_.add(n.name)
        elif isinstance(n, ast.MatchMapping):
            set_.add(n.rest)
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            set_.update(n.names)
    return {name: line for name, line in read.items() if name not in set_}


def homeless(text):
    """Names that a Python file reads at a place where nothing sets them.

    Unlike unbound(), it knows where a name counts: a parameter is not there for a line
    that has slipped out of its function.
    """
    tree = ast.parse(text)
    if any(isinstance(n, ast.alias) and n.name == "*" for n in ast.walk(tree)):
        return set()
    top = symtable.symtable(text, "file", "exec")
    tables = [top]
    for t in tables:
        tables += t.get_children()
    known = set(dir(builtins)) | {"__file__", "__path__", "__annotations__"}
    for t in tables:
        for s in t.get_symbols():
            sets = s.is_assigned() or s.is_imported() or s.is_annotated()
            if (t is top and (sets or s.is_namespace())) or (
                sets and s.is_declared_global()
            ):
                known.add(s.get_name())
    return {
        s.get_name()
        for t in tables
        for s in t.get_symbols()
        if s.is_referenced()
        and (t is top or s.is_global())
        and s.get_name() not in known
    }


def astray(path, text, before):
    """What a repaired Python file reads where it is not set, unlike the original."""
    if not path.endswith(".py"):
        return []
    try:
        return sorted(homeless(text) - homeless(before))
    except (SyntaxError, ValueError, RecursionError):
        return []


def functions(text):
    """The functions of a Python file as (name, first line, last line, how it ends).

    A function gives a result, gives nothing, or it cannot be told, because it only
    raises an error or is not written yet.
    """
    found = []
    for n in ast.walk(ast.parse(text)):
        if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        ends, todo = "nothing", list(n.body)
        while todo and ends != "result":
            x = todo.pop()
            if isinstance(x, (ast.Yield, ast.YieldFrom)):
                ends = "result"
            elif isinstance(x, ast.Return) and x.value:
                empty = isinstance(x.value, ast.Constant) and x.value.value is None
                ends = ends if empty else "result"
            # What a function inside this one returns is its own affair.
            if not isinstance(
                x, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)
            ):
                todo += ast.iter_child_nodes(x)
        if ends == "nothing" and isinstance(n.body[-1], ast.Raise):
            ends = "unknown"
        found.append((n.name, n.lineno, n.end_lineno, ends))
    return found


def ending(text, node):
    """Whether some Python code gives a result, as functions() tells it."""
    held = [
        (last - first, ends)
        for name, first, last, ends in functions(text)
        if name == node.name and node.start_line <= first <= node.end_line
    ]
    return max(held)[1] if held else "unknown"


def wanted(text, line, name):
    """Whether a call on this line of a Python file does something with the result."""
    tree = ast.parse(text)
    # A call that is a whole statement, waited for or not, drops what it gets.
    dropped = {
        id(n.value.value if isinstance(n.value, ast.Await) else n.value)
        for n in ast.walk(tree)
        if isinstance(n, ast.Expr)
    }
    return any(
        id(n) not in dropped
        for n in ast.walk(tree)
        if isinstance(n, ast.Call)
        and n.lineno <= line <= n.end_lineno
        and name in (getattr(n.func, "id", ""), getattr(n.func, "attr", ""))
    )


def unset(path, text, before):
    """Names that an edited file reads although what set them is gone.

    Such a file can be parsed, and fails when it gets there. What the original did not
    set either is no news about the edit.
    """
    if path.endswith(".py"):
        try:
            old = unbound(before)
        except (SyntaxError, ValueError, RecursionError):
            return []
        return sorted((n, line) for n, line in unbound(text).items() if n not in old)
    if not path.endswith(SCRIPTS):
        return []
    found = []
    for name in dict.fromkeys(DECLARED.findall(before)):
        if name in DECLARED.findall(text):
            continue
        # Nothing else may bring the name: no parameter, import or pattern.
        used = re.compile(
            rf"(?<![\w$.\"'`]){re.escape(name)}(?![\w$\"'`]|\s*[:=](?!=))"
        )
        old = len(used.findall(before))
        rows = [
            n
            for n, row in enumerate(text.splitlines(), 1)
            if used.search(QUOTED.sub("", row))
        ]
        if rows and old >= len(rows):
            found.append((name, rows[0]))
    return found


def restored(g, path, text, line):
    """The draft with the lines around a syntax error as they were before the edit.

    As little as possible is put back: the nearest place first, and the next one if the
    parser still finds an error.
    """
    a, b = g.sources[path].splitlines(True), text.splitlines(True)
    blocks = SequenceMatcher(None, a, b, False).get_opcodes()
    edits = [t for t in blocks if t[0] != "equal"]
    edits.sort(key=lambda t: max(t[3] + 1 - line, line - max(t[4], t[3] + 1), 0))
    back = set()
    for edit in edits:
        back.add(edit)
        tried = "".join(
            "".join(a[t[1] : t[2]] if t in back else b[t[3] : t[4]]) for t in blocks
        )
        if not meaning.mistake(path, tried, g.sources[path]):
            return tried
    return None


def way_back(g, texts, errors):
    """The repair that fixed rules can make of a syntax error, if there is one."""
    files = []
    for d in errors:
        if not d.certain or d.earlier:
            continue
        text = restored(g, d.path, texts[d.path], d.line)
        if text is None:
            return None
        files.append(mended(g, texts, d.path, text))
    if not files:
        return None
    where = some([f"{d.path.rpartition('/')[2]}:{d.line}" for d in errors], 2)
    return Repair(
        title=f"Put back the lines as they were around {where}",
        why="The text before your edit could be parsed"
        + ("" if all(f.original for f in files) else ". Your other edits stay"),
        files=files,
    )

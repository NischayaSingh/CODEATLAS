"""What an edit means: which functions, values and addresses differ, and in what way.

Two texts of a file are compared by what they say, so comments, spacing and code that
only moved do not count. Python is compared as its syntax tree, the other languages as
their words without comments.
"""

import ast
import copy
import re
from collections import Counter
from difflib import SequenceMatcher
from functools import lru_cache
from typing import NamedTuple

from pydantic import BaseModel, Field

from ..adapters import cobol, fortran, java, script
from ..adapters.registry import suffix
from ..adapters.syntax import errors, line, text, tree
from ..indexing.engine import DEFS, chain
from ..indexing.modules import SCRIPTS, SOLIDITY
from .guards import guards
from .intel import CALLABLE, DECLARED, IDLE

# How strongly each kind of edit can be felt by code that uses it, from 0 to 1. These
# are judgements, not measured chances; docs/AI_IMPACT.md gives the reasons.
STRENGTH = {
    "async": 0.9,
    "unread": 0.8,
    "api": 0.8,
    "returns": 0.75,
    "data": 0.7,
    "raises": 0.65,
    "logic": 0.6,
    # What protects the project. As strong as any other change to how it works, so
    # that naming it does not change the estimate.
    "access": 0.6,
    "checks": 0.6,
    "handling": 0.6,
    "value": 0.6,
    "fields": 0.6,
    "signature": 0.5,
    "wrappers": 0.5,
    "statement": 0.4,
    "types": 0.3,
    "optional": 0.15,
}
BRACED = (*SCRIPTS, *SOLIDITY, ".java")
FORTRAN = tuple(fortran.SUFFIXES)
JCL = (".jcl", ".proc")
WORD = re.compile(r"[\w$]+|[^\w\s]")
FAILS = {"throw", "revert", "require"}


class Aspect(BaseModel):
    kind: str
    text: str
    before: str = ""
    after: str = ""
    line: int = 0


class Altered(BaseModel):
    """One function, class, value or address that an edit changes."""

    id: str
    name: str
    kind: str
    path: str
    line: int
    version: str = "original"  # which text the line is in: original or draft
    status: str  # changed, added, removed, renamed or moved
    was: str = ""  # the id it had, when that is another one
    was_name: str = ""
    aspects: list[Aspect] = Field(default_factory=list)

    @property
    def strength(self):
        return max((STRENGTH.get(a.kind, 0) for a in self.aspects), default=0)


class Param(BaseModel):
    name: str
    needed: bool = True
    form: str = "either"  # place, either, name, rest or names
    said: str = ""  # its type and default, as written


class Shape(BaseModel):
    """What a piece of code says, apart from how it is laid out."""

    params: list[Param] | None = None
    result: str = ""  # the declared result type
    head: str = ""  # words such as public or export
    wrappers: list[str] = Field(default_factory=list)
    waits: bool = False
    gives: list[str] = Field(default_factory=list)
    fails: list[str] = Field(default_factory=list)
    body: str = ""


# Syntax ---------------------------------------------------------------------


def checked(path):
    """Whether broken syntax can be told in this language."""
    return path.endswith((".py", *BRACED))


def unbalanced(source):
    """The first bracket in Java code that has no partner, as (line, bracket)."""
    pairs = {")": "(", "]": "[", "}": "{"}
    held = []
    for number, row in enumerate(java.clean(source).splitlines(), 1):
        for c in row:
            if c in "([{":
                held.append((number, c))
            elif c in pairs and (not held or held.pop()[1] != pairs[c]):
                return number, c
    return held[-1] if held else None


def parsed(path, source):
    return (
        tree("sol", source)
        if path.endswith(SOLIDITY)
        else script.parse_as(path, source)
    )


class Mistake(NamedTuple):
    line: int
    text: str
    column: int = 0  # from 1, or 0 where the parser does not say
    # Not certain: the parser gave up, which says nothing about the file.
    certain: bool = True


def mistake(path, source, before=""):
    """What is wrong with a file's syntax, or None.

    A parser may not know the newest syntax, so for TypeScript, JavaScript and Solidity
    only mistakes that the earlier text did not have count.
    """
    if path.endswith(".py"):
        try:
            ast.parse(source)
        except SyntaxError as exc:
            said = exc.msg or "invalid syntax"
            said = said[:1].upper() + said[1:]
            return Mistake(exc.lineno or 1, said, max(0, exc.offset or 0))
        except (ValueError, RecursionError) as exc:
            return Mistake(1, str(exc), certain=False)
        return None
    if path.endswith(".java"):
        found = unbalanced(source)
        if not found or unbalanced(before):
            return None
        return Mistake(found[0], f"“{found[1]}” has no partner")
    if path.endswith((*SCRIPTS, *SOLIDITY)):
        root = parsed(path, source)
        if not root.has_error:
            return None
        earlier = parsed(path, before) if before else None
        if earlier and earlier.has_error and errors(root) <= errors(earlier):
            return None
        wrong = [n for n in walk(root) if n.type == "ERROR" or n.is_missing]
        at = min(wrong, key=lambda n: n.start_point, default=root)
        said = " ".join(text(at).split())[:40]
        row = source.split("\n")[at.start_point[0]].encode()
        return Mistake(
            line(at),
            f"Unexpected “{said}”" if said else "Something is missing here",
            len(row[: at.start_point[1]].decode(errors="ignore")) + 1,
        )
    return None


def walk(node):
    queue = [node]
    while queue:
        at = queue.pop()
        yield at
        queue.extend(at.children)


# Python ---------------------------------------------------------------------


@lru_cache(maxsize=64)
def python(source):
    """A file's syntax tree, and its functions and classes by their first line."""
    root = ast.parse(source)
    found = {n.lineno: n for n in ast.walk(root) if isinstance(n, DEFS)}
    return root, found


def idle(node):
    """Text on its own, such as a docstring."""
    return isinstance(node, ast.Expr) and (
        isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)
    )


def said(node):
    """Code as text without its layout. Functions inside it go by their name."""
    if isinstance(node, DEFS):
        return f"<{node.name}>"
    if isinstance(node, list):
        return "[" + ",".join(said(n) for n in node if not idle(n)) + "]"
    if not isinstance(node, ast.AST):
        return repr(node)
    parts = [
        f"{name}={said(value)}"
        for name, value in ast.iter_fields(node)
        if name not in ("ctx", "type_comment", "kind")
    ]
    return f"{type(node).__name__}({','.join(parts)})"


def own(nodes):
    """Everything in some statements, without entering functions inside them."""
    queue = list(nodes)
    while queue:
        at = queue.pop(0)
        yield at
        if not isinstance(at, (*DEFS, ast.Lambda)):
            queue = [*ast.iter_child_nodes(at), *queue]


class Unnamed(ast.NodeTransformer):
    """Numbers the names that only one function knows, in the order they come up."""

    def __init__(self, names):
        self.names = {}
        self.own = names

    def visit_Name(self, node):
        if node.id in self.own:
            node.id = self.names.setdefault(node.id, f"<{len(self.names)}>")
        return node


def unnamed(at):
    """A function without the names of its own variables: another name changes nothing.

    Names that something else can see stay: parameters, which callers may use, what is
    global, and everything if the function hands out or looks up names."""
    inner = list(ast.walk(at))
    looks = {"locals", "vars", "eval", "exec", "dir"}
    names = {n.id for n in inner if isinstance(n, ast.Name)}
    if names & looks or any(isinstance(n, (*DEFS, ast.Lambda)) for n in inner[1:]):
        return at
    shared = {a.arg for a in inner if isinstance(a, ast.arg)}
    for n in inner:
        if isinstance(n, (ast.Global, ast.Nonlocal)):
            shared.update(n.names)
    own = {
        n.id for n in inner if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)
    }
    return Unnamed(own - shared).visit(copy.deepcopy(at))


def python_params(node, method):
    a = node.args
    places = a.posonlyargs + a.args
    values = [None] * (len(places) - len(a.defaults)) + a.defaults
    found = []

    def add(arg, form, default=None, needed=True):
        kept = [arg.annotation and ast.unparse(arg.annotation)]
        kept.append(default is not None and "= " + ast.unparse(default))
        found.append(
            Param(
                name=arg.arg,
                form=form,
                needed=needed and default is None,
                said=" ".join(filter(None, kept)),
            )
        )

    for arg, value in zip(places, values, strict=True):
        add(arg, "place" if arg in a.posonlyargs else "either", value)
    still = any(chain(d) == "staticmethod" for d in node.decorator_list)
    if method and not still:
        found = found[1:]
    if a.vararg:
        add(a.vararg, "rest", needed=False)
    for arg, value in zip(a.kwonlyargs, a.kw_defaults, strict=True):
        add(arg, "name", value)
    if a.kwarg:
        add(a.kwarg, "names", needed=False)
    return found


def python_shape(source, node):
    root, found = python(source)
    at = found.get(node.start_line)
    if at is None:
        return Shape(body=said(root.body)) if node.kind == "module" else None
    wrappers = [ast.unparse(d) for d in at.decorator_list]
    if isinstance(at, ast.ClassDef):
        bases = said([*at.bases, *(k.value for k in at.keywords)])
        return Shape(head=bases, wrappers=wrappers, body=said(at.body))
    plain = unnamed(at)
    inner = list(own(plain.body))
    gives = [
        said(n.value)
        for n in inner
        if isinstance(n, (ast.Return, ast.Yield, ast.YieldFrom)) and n.value
    ]
    return Shape(
        params=python_params(at, node.kind == "method"),
        result=ast.unparse(at.returns) if at.returns else "",
        wrappers=wrappers,
        waits=isinstance(at, ast.AsyncFunctionDef),
        gives=gives,
        fails=[said(n) for n in inner if isinstance(n, (ast.Raise, ast.Assert))],
        body=said(plain.body),
    )


# Other languages ------------------------------------------------------------


@lru_cache(maxsize=64)
def words(path, source):
    """A file's words as (line, word), without comments and layout."""
    kind = suffix(path)
    if kind in (*SCRIPTS, *SOLIDITY):
        found = []
        queue = [parsed(path, source)]
        while queue:
            at = queue.pop()
            if at.type == "comment":
                continue
            if at.children and at.type != "string":
                queue.extend(reversed(at.children))
            elif word := text(at).strip():
                if at.type == "string":
                    word = '"' + word[1:-1] + '"'
                found.append((line(at), word))
        # Formatters add and remove these.
        return [
            w
            for i, w in enumerate(found)
            if w[1] != ";"
            and not (w[1] == "," and i + 1 < len(found) and found[i + 1][1] in ")]}")
        ]
    if kind == ".java":
        rows = java.LITERALS.sub(
            lambda m: re.sub(r"[^\n]", " ", m[0]) if m[0][0] == "/" else m[0], source
        ).splitlines()
        pattern = re.compile(r'"(?:\\.|[^"\\])*"|' + WORD.pattern)
        return [(n, w) for n, row in enumerate(rows, 1) for w in pattern.findall(row)]
    if kind in JCL:
        rows = [(r, n) for n, r in enumerate(source.splitlines(), 1)]
        rows = [(r, n) for r, n in rows if not r.startswith("//*")]
    elif kind in FORTRAN:
        rows = [(row[0], row[1]) for row in fortran.normalize(source, path)]
    else:
        rows = cobol.normalize(source)
    return [(n, w.upper()) for row, n in rows for w in re.findall(r"[\w-]+|\S", row)]


def children(g, node):
    return [n for n in g.nodes.values() if n.parent_id == node.id and n.path]


def spans(g, node):
    """The lines of code inside other code, which has a comparison of its own."""
    return [
        (c.start_line, c.end_line)
        for c in children(g, node)
        if c.start_line > node.start_line or node.kind in ("module", "class")
        if c.kind != "endpoint"
    ]


def own_words(g, node):
    found = words(node.path, g.sources.get(node.path, ""))
    if node.kind == "module":
        found = list(found)
    else:
        found = [w for w in found if node.start_line <= w[0] <= node.end_line]
    held = spans(g, node)
    if node.kind == "class" and node.start_line == node.end_line:
        held = []
    return [w for w in found if not any(a <= w[0] <= b for a, b in held)]


def matching(found, start):
    """The place of the bracket that closes the one at `start`."""
    depth = 0
    for i in range(start, len(found)):
        depth += (found[i][1] in "([{") - (found[i][1] in ")]}")
        if not depth:
            return i
    return len(found)


def parted(found):
    """Groups of words between the commas that are not inside brackets."""
    groups, depth = [[]], 0
    for word in found:
        if word in ("(", "[", "{", "<"):
            depth += 1
        elif word in (")", "]", "}", ">"):
            depth -= 1
        if word == "," and depth <= 0:
            groups.append([])
        else:
            groups[-1].append(word)
    return [g for g in groups if g]


def braced_params(path, found):
    params = []
    for group in parted(found):
        scripted = path.endswith(SCRIPTS)
        rest = "..." in group or group[0].startswith("...")
        plain = [w for w in group if re.match(r"[A-Za-z_$][\w$]*$", w)]
        if scripted:
            if plain[:1] == ["this"] and ":" in group:
                continue
            head = group[: group.index(":")] if ":" in group else group
            plain = [w for w in head if re.match(r"[A-Za-z_$][\w$]*$", w)] or plain
        name = (plain[0] if scripted else plain[-1]) if plain else "?"
        optional = scripted and ("=" in group or "?" in group[:3] or "?:" in group)
        params.append(
            Param(
                name=name,
                needed=not optional and not rest,
                form="rest" if rest else "place",
                said=" ".join(group),
            )
        )
    return params


def braced_shape(g, node):
    found = own_words(g, node)
    if node.kind not in CALLABLE or not node.path.endswith((*BRACED, *FORTRAN)):
        return Shape(body=" ".join(w for _, w in found))
    name = node.name.upper() if node.path.endswith(FORTRAN) else node.name
    at = next((i for i, w in enumerate(found) if w[1] == name), -1)
    opened = next(
        (i for i in range(at + 1, min(at + 14, len(found))) if found[i][1] == "("), -1
    )
    bare = [w for _, w in found]
    if at < 0 or opened < 0 or "{" in bare[at:opened]:
        return Shape(body=" ".join(bare))
    closed = matching(found, opened)
    begin = next(
        (i for i in range(closed, len(found)) if bare[i] in ("{", "=>")), closed
    )
    if node.path.endswith(FORTRAN):
        begin = closed
    after = [i for i in range(begin, len(found))]

    def rows(starts):
        """What follows some words on their line."""
        return [
            " ".join(w for n, w in found[i + 1 :] if n == found[i][0])
            for i in after
            if bare[i] in starts
        ]

    return Shape(
        params=braced_params(node.path, bare[opened + 1 : closed]),
        result=" ".join(bare[closed + 1 : begin]).removeprefix(":").strip(),
        head=" ".join(w for w in bare[:at] if w not in ("async", "function")),
        waits="async" in bare[:opened],
        gives=rows({"return"}),
        fails=rows(FAILS),
        body=" ".join(bare[begin:]),
    )


def shape(g, node):
    source = g.sources.get(node.path)
    if source is None:
        return None
    if node.path.endswith(".py"):
        return python_shape(source, node)
    return braced_shape(g, node)


# Comparing ------------------------------------------------------------------


def renaming(names):
    """Reads code as if a rename had already happened in it."""
    if not names:
        return lambda s: s
    either = "|".join(sorted(map(re.escape, names), key=len, reverse=True))
    tree_names = re.compile(rf"\b((?:id|attr|name)='|<)({either})('|>)")
    bare = re.compile(rf"(?<![\w$'\"])({either})(?![\w$'\"])")

    def apply(s):
        s = tree_names.sub(lambda m: m[1] + names[m[2]] + m[3], s)
        return bare.sub(lambda m: names[m[1]], s)

    return apply


def difference(before, after):
    """The first lines that differ, for showing: (before, after, how far down)."""
    a, b = before.splitlines(), after.splitlines()
    plain = [[" ".join(x.split()) for x in rows] for rows in (a, b)]
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, *plain, False).get_opcodes():
        if tag == "equal":
            continue
        old = [x.strip() for x in a[i1:i2] if x.strip() and not note(x)]
        new = [x.strip() for x in b[j1:j2] if x.strip() and not note(x)]
        if old or new:
            return "\n".join(old[:3])[:240], "\n".join(new[:3])[:240], j1
    return "", "", 0


def note(row):
    return bool(re.match(r"\s*(#|//|/\*|\*[/ ]|\*$|!)", row))


def excerpt(g, node):
    rows = g.sources.get(node.path, "").splitlines()
    return "\n".join(rows[node.start_line - 1 : node.end_line])


def listed(names):
    return ", ".join(names[:4]) + (" and more" if len(names) > 4 else "")


def signature(old, new):
    """How what a function takes has changed."""
    if old.params is None or new.params is None:
        return
    was = {p.name: p for p in old.params}
    now = {p.name: p for p in new.params}
    came = [p for p in new.params if p.name not in was]
    left = [p for p in old.params if p.name not in now]
    needed = [p.name for p in came if p.needed]
    if needed:
        yield "signature", f"Callers must now also give {listed(needed)}"
    if spare := [p.name for p in came if not p.needed]:
        yield "optional", f"Takes {listed(spare)} as well, which callers may leave out"
    if left:
        yield "signature", f"No longer takes {listed([p.name for p in left])}"
    both = [p for p in new.params if p.name in was]
    if stricter := [p.name for p in both if p.needed and not was[p.name].needed]:
        yield "signature", f"{listed(stricter)} can no longer be left out"
    order = [p.name for p in old.params if p.name in now]
    if order != [p.name for p in both]:
        yield "signature", "Takes the same values in another order"
    for p in both:
        if p.said != was[p.name].said and p.needed == was[p.name].needed:
            kind = "types" if p.needed else "logic"
            yield kind, f"{p.name} is declared differently"
            break
        if p.form != was[p.name].form:
            yield "signature", f"{p.name} is passed in another way"
            break


def compare(old_g, new_g, old, new, names):
    """The ways one piece of code differs between two versions."""
    found = differences(old_g, new_g, old, new, names)
    if not found:
        return found
    at = found[0]
    place = dict(before=at.before, after=at.after, line=at.line)
    # Said first, as these matter most to whoever reviews the change.
    kept = protects(old_g, new_g, old, new, renaming(names))
    return [*(Aspect(kind=k, text=t, **place) for k, t in kept), *found]


def differences(old_g, new_g, old, new, names):
    a, b = shape(old_g, old), shape(new_g, new)
    if a is None or b is None:
        return []
    same = renaming(names)
    before, after, down = difference(excerpt(old_g, old), excerpt(new_g, new))
    place = dict(before=before, after=after, line=new.start_line + down)
    found = [Aspect(kind=k, text=t, **place) for k, t in signature(a, b)]

    def add(kind, words):
        found.append(Aspect(kind=kind, text=words, **place))

    if a.waits != b.waits:
        add("async", "Now has to be awaited" if b.waits else "No longer runs async")
    if a.result != b.result:
        add(
            "types",
            f"Declared to give {b.result or 'anything'}, not {a.result or 'anything'}",
        )
    if same(a.head) != b.head:
        add("fields" if new.kind == "class" else "types", "Its declaration changed")
    if [same(w) for w in a.wrappers] != b.wrappers:
        gone = [w for w in a.wrappers if same(w) not in b.wrappers]
        come = [w for w in b.wrappers if w not in map(same, a.wrappers)]
        add("wrappers", "Other decorators around it: " + listed([*come, *gone]))
    if same(a.body) == b.body:
        return found
    if new.kind in ("class", "copybook"):
        add("fields", "What it holds changed")
        return found
    gives = [same(x) for x in a.gives]
    if Counter(same(x) for x in a.fails) != Counter(b.fails):
        more = len(b.fails) > len(a.fails)
        add("raises", "Can fail in a new way" if more else "Fails in other cases")
    if gives != b.gives:
        add("returns", "What it gives back changed")
    else:
        add("logic", "How it works changed")
    return found


def protects(old_g, new_g, old, new, same):
    """What an edit does to checks, permissions and the handling of errors."""
    if new.kind not in CALLABLE:
        return []
    if new.path.endswith(".py"):
        trees = [
            python(g.sources[n.path])[1].get(n.start_line)
            for g, n in ((old_g, old), (new_g, new))
        ]
        if not all(trees):
            return []
        # Without what is only said about the code.
        texts = [
            "\n".join(
                map(
                    ast.unparse,
                    [
                        *t.decorator_list,
                        t.args,
                        *(s for s in t.body if not idle(s)),
                    ],
                )
            )
            for t in trees
        ]
        return guards(old_g, new_g, old, new, texts, same, trees)
    texts = [
        " ".join(w for _, w in own_words(g, n)) for g, n in ((old_g, old), (new_g, new))
    ]
    return guards(old_g, new_g, old, new, texts, same)


def alike(a, b):
    if a is None or b is None or not a.body:
        return 0
    if a.body == b.body:
        return 1
    parts = [WORD.findall(x.body) for x in (a, b)]
    if min(map(len, parts)) < 12:
        return 0
    return SequenceMatcher(None, *parts, False).ratio()


def pairs(old_g, new_g, gone, come):
    """Code that has another name or place now: (old id, new id)."""
    ranked = []
    for a in gone:
        one = shape(old_g, a)
        for b in come:
            if a.kind != b.kind and not {a.kind, b.kind} <= {"function", "method"}:
                continue
            two = shape(new_g, b)
            if a.name == b.name:
                likeness = 1 if a.path != b.path else 0.9
            else:
                # A function that calls itself also changes in its own body.
                own_name = renaming({a.name: b.name})
                seen = one and one.model_copy(update={"body": own_name(one.body)})
                likeness = alike(seen, two) if a.path == b.path else 0
            if likeness > 0.6:
                ranked.append((likeness, a.id, b.id))
    found = {}
    for _, a, b in sorted(ranked, key=lambda r: (-r[0], r[1], r[2])):
        if a not in found and b not in found.values():
            found[a] = b
    return found


def symbols(g, path):
    return {
        n.id: n
        for n in g.nodes.values()
        if n.path == path and n.kind not in ("file", "endpoint")
    }


def top_level(path, source, g):
    """What stands outside any function in a file: names with a value, and the rest."""
    values, rest, imports = {}, [], []
    if path.endswith(".py"):
        for s in python(source)[0].body:
            if isinstance(s, DEFS) or idle(s):
                continue
            targets = (
                s.targets if isinstance(s, ast.Assign) else [getattr(s, "target", 0)]
            )
            if isinstance(s, (ast.Import, ast.ImportFrom)):
                imports += [(s.lineno, ast.unparse(s))]
            elif isinstance(s, (ast.Assign, ast.AnnAssign, ast.AugAssign)) and all(
                isinstance(t, ast.Name) for t in targets
            ):
                for t in targets:
                    old = values.get(t.id, ("", 0))[0]
                    values[t.id] = (old + said(s), s.lineno)
            else:
                rest.append((s.lineno, said(s)))
        return values, rest, imports
    if not path.endswith(BRACED):
        return values, rest, imports
    homes = [n for n in g.nodes.values() if n.path == path]
    homes = [n for n in homes if n.kind == "module" or n.kind == "class"]
    rows = {}
    for home in homes:
        if home.kind == "class" and path.endswith(SCRIPTS):
            continue
        for number, word in own_words(g, home):
            if home.kind == "module" and any(
                c.start_line <= number <= c.end_line for c in homes if c is not home
            ):
                continue
            rows.setdefault(number, []).append(word)
    for number, row in sorted(rows.items()):
        joined = " ".join(row)
        if re.match(
            r"(public |abstract |final |export )*(class|interface|contract)\b", joined
        ):
            continue
        if re.match(r"import\b|package\b|export (\*|\{)", joined):
            imports.append((number, joined))
        elif not IDLE.match(joined) and (
            name := re.search(r"([\w$]+) (?:: [^=]+)?=(?! ?[=>])", joined)
            or DECLARED.search(joined + ";")
        ):
            values[name[1]] = (joined, number)
        elif re.search(r"\w", joined):
            rest.append((number, joined))
    return values, rest, imports


def uses(path, source, name, first=1, last=10**9):
    """The first line between two others that uses a name in code, or 0."""
    if path.endswith(".py"):
        try:
            root = python(source)[0]
        except SyntaxError:
            return 0
        found = []
        for n in ast.walk(root):
            at = getattr(n, "lineno", 0)
            if not first <= at <= last:
                continue
            if name in (getattr(n, "id", ""), getattr(n, "attr", "")) or (
                isinstance(n, (ast.Import, ast.ImportFrom))
                and any(name in a.name.split(".") for a in n.names)
            ):
                found.append(at)
        return min(found, default=0)
    fold = not path.endswith(BRACED)
    wanted = name.upper() if fold else name
    return next(
        (n for n, w in words(path, source) if w == wanted and first <= n <= last), 0
    )


# Calls ----------------------------------------------------------------------


class Call(BaseModel):
    places: int
    said: list[str] = Field(default_factory=list)  # what stands in each place
    names: list[str] = Field(default_factory=list)
    open: bool = False  # it spreads a list, so its size is not known


def calls_at(path, source, number, name):
    """The calls of a name on a line, with what each hands over."""
    if path.endswith(".py"):
        found = []
        for n in ast.walk(python(source)[0]):
            if not isinstance(n, ast.Call) or n.lineno != number:
                continue
            if (chain(n.func) or "").rsplit(".", 1)[-1] != name:
                continue
            found.append(
                Call(
                    places=len(n.args),
                    said=[ast.unparse(a) for a in n.args],
                    names=[k.arg for k in n.keywords if k.arg],
                    open=any(isinstance(a, ast.Starred) for a in n.args)
                    or any(k.arg is None for k in n.keywords),
                )
            )
        return found
    if not path.endswith(BRACED):
        return []
    rows = words(path, source)
    found = []
    for i, (at, word) in enumerate(rows[:-1]):
        if at == number and word == name and rows[i + 1][1] == "(":
            given = [w for _, w in rows[i + 2 : matching(rows, i + 1)]]
            groups = parted(given)
            wide = any(g[0].startswith("...") for g in groups)
            said = [" ".join(g) for g in groups]
            found.append(Call(places=len(groups), said=said, open=wide))
    return found


def given(params, call):
    """The names of what a call hands over a value for."""
    places = [p for p in params if p.form in ("place", "either")]
    return {p.name for p in places[: call.places]} | set(call.names)


def misfit(params, call):
    """Why a call does not fit what a function takes; empty if it does, None if the
    source does not say."""
    if params is None or call.open:
        return None
    places = [p for p in params if p.form in ("place", "either")]
    if call.places > len(places) and not any(p.form == "rest" for p in params):
        taken = f"only {len(places)} {'is' if len(places) == 1 else 'are'} taken"
        return (
            f"it passes {call.places} values and {taken if places else 'none is taken'}"
        )
    filled = given(params, call)
    lacking = [p.name for p in params if p.needed and p.name not in filled]
    if lacking:
        return f"it does not pass {listed(lacking)}"
    if twice := {p.name for p in places[: call.places]} & set(call.names):
        return f"it passes {listed(sorted(twice))} twice"
    known = {p.name for p in params if p.form in ("either", "name")}
    strange = [n for n in call.names if n not in known]
    if strange and not any(p.form == "names" for p in params):
        return f"it passes {listed(strange)}, which is not taken"
    return ""


def shifted(was, now, before, call):
    """A value that a call still hands over in the same place, where the function now
    takes something else. Empty if there is none."""
    if was is None or now is None or call.open or before.open:
        return ""
    old, new = (
        [p.name for p in params if p.form in ("place", "either")]
        for params in (was, now)
    )
    kept = {p.name for p in now}
    for i, (a, b) in enumerate(zip(before.said, call.said, strict=False)):
        if i >= min(len(old), len(new)):
            break
        # A name that is gone altogether may only have been renamed.
        if a == b and old[i] != new[i] and old[i] in kept:
            return f"{b[:60]} was handed over as {old[i]} and now arrives as {new[i]}"
    return ""

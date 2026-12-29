"""What Python runs for certain, read from the source of a file.

An edit that takes something away does harm only where a program gets to. Here are the
places that it surely gets to: while a file is loaded, and each time that a function is
called. Everything behind a condition, or where an error may be caught, is left out.
"""

import ast

# After these the rest of a function need not run, and with these an error is expected.
LEAVES = {"skip", "importorskip", "xfail", "exit", "_exit", "abort"}
EXPECTS = {"raises", "suppress", "assertRaises", "assertRaisesRegex", "deprecated_call"}
MARKED = {"skip", "skipif", "xfail", "skipIf", "skipUnless", "expectedFailure"}
# No name can be this word.
IMPORTED = "import"
DEFS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)


def called(node):
    """The last name of what a call runs: skip for pytest.skip()."""
    to = node.func if isinstance(node, ast.Call) else node
    return getattr(to, "attr", "") or getattr(to, "id", "")


def reads(nodes, later=False, inside=False):
    """The names that some code reads whatever happens, each with its lines.

    What is read from something else, as in `tax.rate`, has a dot before it: `.rate`.
    `later` is for files whose annotations wait, and `inside` for the body of a function,
    where the annotation of a variable is never looked at. The lines of what is imported
    are under IMPORTED.
    """
    found = {}

    def typed(node):
        return [] if later or not node else [node]

    def parts(n):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            a = n.args
            first = [*a.defaults, *(d for d in a.kw_defaults if d)]
            if isinstance(n, ast.Lambda):
                return first
            given = [*a.posonlyargs, *a.args, *a.kwonlyargs, a.vararg, a.kwarg]
            for arg in given:
                first += typed(arg and arg.annotation)
            return [*n.decorator_list, *first, *typed(n.returns)]
        if isinstance(n, ast.AnnAssign):
            said = [] if inside else typed(n.annotation)
            return [*said, *([n.value] if n.value else []), n.target]
        if isinstance(n, (ast.If, ast.IfExp, ast.While)):
            return [n.test]
        if isinstance(n, (ast.For, ast.AsyncFor)):
            return [n.iter]
        if isinstance(n, ast.BoolOp):
            return n.values[:1]
        if isinstance(n, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            return [n.generators[0].iter]
        if isinstance(n, (ast.Try, ast.TryStar)):
            return n.finalbody if n.handlers else [*n.body, *n.orelse, *n.finalbody]
        if isinstance(n, (ast.With, ast.AsyncWith)):
            if any(called(i.context_expr) in EXPECTS for i in n.items):
                return n.items
        if isinstance(n, ast.Match):
            return [n.subject]
        return ast.iter_child_nodes(n)

    todo = [*nodes]
    while todo:
        n = todo.pop()
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            found.setdefault(IMPORTED, set()).add(n.lineno)
        if isinstance(getattr(n, "ctx", None), ast.Load):
            if isinstance(n, ast.Name):
                found.setdefault(n.id, set()).add(n.lineno)
            elif isinstance(n, ast.Attribute):
                found.setdefault("." + n.attr, set()).add(n.lineno)
        todo += parts(n)
    return found


def waits(tree):
    """Whether annotations are kept as text: `from __future__ import annotations`."""
    return any(
        isinstance(n, ast.ImportFrom)
        and n.module == "__future__"
        and any(a.name == "annotations" for a in n.names)
        for n in tree.body
    )


def at_load(text):
    """What a Python file reads for certain while it is loaded.

    The body of a function waits until it is called. What decorates it, its defaults and
    the types it is written with do not, and neither does the body of a class.
    """
    tree = ast.parse(text)
    return reads([tree], waits(tree))


def own(node):
    """A piece of code and what is in it, without the functions and classes in it."""
    todo = [node]
    while todo:
        n = todo.pop()
        yield n
        todo += [c for c in ast.iter_child_nodes(n) if not isinstance(c, DEFS)]


def at_call(text):
    """What each function of a file reads for certain when it is called.

    By name and line, as (name, line of its `def`). A generator runs only when somebody
    asks it for a value, and an async function when it is awaited, so both are left out.
    So is a test that is marked to be skipped or to fail.
    """
    tree = ast.parse(text)
    later, found = waits(tree), {}
    for f in ast.walk(tree):
        if not isinstance(f, ast.FunctionDef):
            continue
        inner = [n for statement in f.body for n in own(statement)]
        marks = {called(n) for d in f.decorator_list for n in ast.walk(d)}
        if marks & MARKED or any(
            isinstance(n, (ast.Yield, ast.YieldFrom)) for n in inner
        ):
            continue
        sure = []
        for statement in f.body:
            sure.append(statement)
            if any(
                isinstance(n, (ast.Return, ast.Raise))
                or isinstance(n, ast.Call)
                and called(n) in LEAVES
                for n in own(statement)
            ):
                break
        found[f.name, f.lineno] = reads(sure, later, inside=True)
    return found


def promised(text):
    """The names that `__all__` of a Python file lists although nothing sets them.

    `from here import *` fails then, and so does whatever loads the file that does it.
    """
    tree = ast.parse(text)
    listed, held, queue = [], set(), [tree]
    while queue:
        n = queue.pop()
        if isinstance(n, ast.alias):
            if n.name == "*":
                return []
            held.add(n.asname or n.name.partition(".")[0])
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            # What is set inside is its own, and may have the same name as what is gone.
            held.add(n.name)
            held |= {
                x for g in ast.walk(n) if isinstance(g, ast.Global) for x in g.names
            }
            continue
        elif isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            held.add(n.id)
        elif isinstance(n, ast.Name) and n.id == "globals":
            return []  # it can set any name
        queue += ast.iter_child_nodes(n)
    for n in tree.body:
        targets = n.targets if isinstance(n, ast.Assign) else [getattr(n, "target", 0)]
        if any(isinstance(t, ast.Name) and t.id == "__all__" for t in targets):
            listed += [
                x.value
                for x in ast.walk(n)
                if isinstance(x, ast.Constant) and isinstance(x.value, str)
            ]
    # With such a function a file can answer for any name.
    return [] if "__getattr__" in held else [n for n in listed if n not in held]

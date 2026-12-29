"""Static indexing. Repository source is read as data and never imported."""

import ast
import builtins
import hashlib
import os
import re
import sqlite3
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

import networkx as nx
from radon.complexity import cc_visit_ast

from ..adapters import script
from ..adapters.registry import registry, suffix
from ..adapters.sql import table_access
from ..adapters.transfers import from_tables
from ..models import Edge, Evidence, Graph, symbol
from .aside import LARGEST, beside, read, set_aside
from .coverage import tally
from .inference import Inference
from .modules import SOLIDITY, connect, settings
from .readme import introduction
from .webtests import link_requests

# Part of every cache key. Raise it when the analysis of unchanged code changes.
VERSION = "v30"
SKIP = {
    ".git",
    "node_modules",
    "bower_components",
    "site-packages",
    "vendor",
    ".venv",
    "venv",
    ".codeatlas",
    "dist",
    "build",
    "__pycache__",
    ".tox",
    ".next",
    ".nuxt",
    ".output",
    ".svelte-kit",
    ".turbo",
    ".yarn",
    "typechain",
    "typechain-types",
}
# Names a method has for the object it belongs to.
SELF = {"self", "cls"}
# How many subclasses may answer one call before it says nothing any more.
MOST_VERSIONS = 40
# How far the class of an argument is followed from call to call.
ROUNDS = 3
DJANGO_MODEL = ("django.db.models.Model", "db.models.base.Model")
DEFS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
BUILTINS = set(dir(builtins))
ORM_WRITES = {
    "create",
    "update",
    "delete",
    "bulk_create",
    "bulk_update",
    "get_or_create",
    "update_or_create",
}
# Whole path words that place a file in an architectural layer, most specific first.
LAYERS = {
    "test": {"test", "tests", "spec", "specs", "conftest"},
    "api": {
        "api",
        "apis",
        "route",
        "routes",
        "router",
        "routers",
        "view",
        "views",
        "controller",
        "controllers",
        "handler",
        "handlers",
        "web",
        "urls",
        "endpoints",
        "rest",
    },
    "service": {"service", "services", "usecase", "usecases", "workflow", "workflows"},
    "data": {
        "data",
        "model",
        "models",
        "db",
        "database",
        "repository",
        "repositories",
        "dao",
        "store",
        "stores",
        "persistence",
        "entity",
        "entities",
        "migrations",
        "ledger",
    },
    "util": {"util", "utils", "helper", "helpers", "common", "lib", "shared"},
}


def db():
    directory = Path(os.getenv("CODEATLAS_DATA", ".codeatlas"))
    directory.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(directory / "atlas.sqlite", timeout=60)
    conn.execute("pragma journal_mode=WAL")
    conn.executescript(
        "create table if not exists repos(id text primary key, root text, graph text); create table if not exists parsed(hash text primary key, value text);"
    )
    return conn


def module(path):
    if path.endswith((*script.SUFFIXES, *SOLIDITY)):
        return script.name_of(path)
    return path[:-3].replace("/", ".").removesuffix(".__init__")


# Decorators that hand a function to a framework, which then runs it.
REGISTERS = set(
    """command task shared_task periodic_task receiver on_event listener listens_for
    errorhandler exception_handler before_request after_request teardown_request
    teardown_appcontext before_app_request after_app_request context_processor
    app_context_processor template_filter app_template_filter template_global
    template_test middleware websocket hookimpl validator field_validator
    model_validator root_validator callback fixture simple_tag inclusion_tag
    register_lookup admin_register""".split()
)


def implicit(node):
    """Constructors and dunder methods are called by the language itself."""
    parts = node.qualname.split(".")
    constructor = len(parts) > 1 and parts[-1] == parts[-2]
    if node.lang == "ts" and node.name in script.LIFECYCLE:
        return True
    constructor = constructor or node.name == "constructor"
    return constructor or (node.name.startswith("__") and node.name.endswith("__"))


def layer(path):
    stem = re.sub(r"\.\w+$", "", path.lower())
    words = set(re.split(r"[/_.\- ]+", stem))
    for name, terms in LAYERS.items():
        if words & terms:
            return name
    return "domain"


def chain(node):
    """`a.b().c` for a call chain, without arguments; None for anything else."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        head = chain(node.value)
        return head and head + "." + node.attr
    if isinstance(node, ast.Call):
        head = chain(node.func)
        return head and head + "()"
    return None


# Ways a method names its own class.
OWN = {"cls", "self.__class__"}


def maker(call):
    """What a call names, with `type(self)()` read as making one of its own class."""
    said = chain(call.func)
    if said == "type()" and call.func.args:
        return "self.__class__" if chain(call.func.args[0]) == "self" else None
    return said


def spelled(node):
    """A name put together in code, with * for the part only known at run time."""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else "*"
    if isinstance(node, ast.JoinedStr):
        said = "".join(
            str(v.value) if isinstance(v, ast.Constant) else "*" for v in node.values
        )
    elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        said = spelled(node.left) + spelled(node.right)
    elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
        said = re.sub(r"%\w", "*", spelled(node.left))
    else:
        return "*"
    return re.sub(r"\*+", "*", said)


# Decorators that turn a method into something read like a value.
GETTERS = {"property", "cached_property", "setter", "getter", "deleter"}
GETTERS |= {"abstractproperty", "classproperty", "hybrid_property"}
# What the language runs for an operation, by the operation.
OPERATORS = {
    ast.Add: "add", ast.Sub: "sub", ast.Mult: "mul", ast.Div: "truediv",
    ast.FloorDiv: "floordiv", ast.Mod: "mod", ast.Pow: "pow",
    ast.BitOr: "or", ast.BitAnd: "and", ast.BitXor: "xor",
    ast.LShift: "lshift", ast.RShift: "rshift", ast.MatMult: "matmul",
    ast.Eq: "eq", ast.NotEq: "ne", ast.Lt: "lt", ast.LtE: "le",
    ast.Gt: "gt", ast.GtE: "ge",
}  # fmt: skip
ASKED = {
    "len": "len", "str": "str", "print": "str", "repr": "repr", "iter": "iter",
    "next": "next", "hash": "hash", "bool": "bool", "int": "int",
    "float": "float", "bytes": "bytes", "reversed": "reversed", "abs": "abs",
    "round": "round", "dir": "dir", "list": "iter", "tuple": "iter", "set": "iter",
    "sorted": "iter", "sum": "iter", "min": "iter", "max": "iter", "any": "iter",
    "all": "iter", "enumerate": "iter", "dict": "iter", "frozenset": "iter",
}  # fmt: skip


def hidden(node):
    """Methods an operation runs without naming them, as (value, method) pairs."""
    pairs = []
    if isinstance(node, (ast.With, ast.AsyncWith)):
        a = "a" if isinstance(node, ast.AsyncWith) else ""
        for item in node.items:
            pairs += [(item.context_expr, a + "enter"), (item.context_expr, a + "exit")]
    elif isinstance(node, (ast.For, ast.comprehension)):
        pairs = [(node.iter, "iter"), (node.iter, "next")]
    elif isinstance(node, ast.AsyncFor):
        pairs = [(node.iter, "aiter"), (node.iter, "anext")]
    elif isinstance(node, ast.Subscript):
        verb = {ast.Load: "get", ast.Store: "set", ast.Del: "del"}[type(node.ctx)]
        pairs = [(node.value, verb + "item")]
    elif isinstance(node, ast.Compare):
        left = node.left
        for op, right in zip(node.ops, node.comparators, strict=True):
            if isinstance(op, (ast.In, ast.NotIn)):
                pairs.append((right, "contains"))
            elif type(op) in OPERATORS:
                pairs.append((left, OPERATORS[type(op)]))
            left = right
    elif isinstance(node, ast.BinOp):
        pairs = [(node.left, OPERATORS[type(node.op)])]
    elif isinstance(node, ast.AugAssign):
        name = OPERATORS[type(node.op)]
        pairs = [(node.target, "i" + name), (node.target, name)]
    elif isinstance(node, (ast.If, ast.While, ast.IfExp)):
        pairs = [(node.test, "bool")]
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        pairs = [(node.operand, "bool")]
    elif isinstance(node, ast.FormattedValue):
        pairs = [(node.value, "repr" if node.conversion == ord("r") else "str")]
    elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        name = ASKED.get(node.func.id)
        if name and node.args:
            pairs = [(node.args[0], name)]
            if name == "iter" and node.func.id != "iter":
                pairs.append((node.args[0], "next"))
    for value, name in pairs:
        said = chain(value)
        if said and not re.match(r"[\w.]*\b(?:range|zip|enumerate)\(\)$", said):
            yield said, f"__{name}__"


def defaults(a):
    """The parameters with a default value, each with that value."""
    places = a.posonlyargs + a.args
    if a.defaults:
        for arg, value in zip(places[-len(a.defaults) :], a.defaults, strict=True):
            yield arg.arg, value
    for arg, value in zip(a.kwonlyargs, a.kw_defaults, strict=True):
        if value is not None:
            yield arg.arg, value


def unfinished(node):
    """A method that only says what its subclasses must provide."""
    for dec in node.decorator_list:
        if (chain(dec) or "").rsplit(".", 1)[-1].startswith("abstract"):
            return True
    body = [
        s
        for s in node.body
        if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))
    ]
    if len(body) != 1 or not isinstance(body[0], ast.Raise):
        return False
    raised = body[0].exc
    raised = raised.func if isinstance(raised, ast.Call) else raised
    return isinstance(raised, ast.Name) and raised.id == "NotImplementedError"


def routed(view):
    """The view a Django route names, or None when it includes other routes."""
    while isinstance(view, ast.Call):
        name = chain(view.func) or ""
        if name.rsplit(".", 1)[-1] == "include":
            return None
        if name.endswith(".as_view"):
            return name.removesuffix(".as_view")
        # A decorator applied in place: login_required(views.home).
        if not view.args:
            return name or None
        view = view.args[0]
    return chain(view)


def given_back(f):
    """The functions in a function that it returns, as a decorator does, by line.

    Whoever calls the outer one gets the inner one, and feels what changes in it.
    """
    inside, returned, todo = set(), [], [*f.body]
    while todo:
        n = todo.pop()
        if isinstance(n, DEFS):
            inside.add(n.name)
            continue
        if isinstance(n, ast.Return) and n.value is not None:
            values = n.value.elts if isinstance(n.value, ast.Tuple) else [n.value]
            returned += [(v.id, n.lineno) for v in values if isinstance(v, ast.Name)]
        todo += ast.iter_child_nodes(n)
    return [(name, line) for name, line in returned if name in inside]


def parse_python(item):
    path, source = item
    tree = ast.parse(source)
    symbols = []
    refs = []
    aliases = {}
    stars = []
    types = {}
    returns = {}
    bases = {}
    tables = {}
    offers = set()
    getters = set()
    outlines = set()
    said = set()
    declared = set()  # parameters written with a type
    renamed = {}  # name = other_function, at the top of the file
    # What each function takes, and what each call hands over.
    params = {}
    calls = []
    mod = module(path)
    lines = source.splitlines()

    def add(kind, q, parent, start, end, **kw):
        node = symbol(
            kind,
            "py",
            path,
            q,
            parent_id=parent,
            start_line=start,
            end_line=end,
            layer=layer(path),
            **kw,
        )
        node.metrics.sloc = sum(bool(x.strip()) for x in lines[start - 1 : end])
        symbols.append(node)
        return node

    root = add("module", mod, "", 1, max(1, len(lines)))
    results = []

    def stored(value, q):
        """What an assigned value says about its type, for `self.x = value`."""
        if isinstance(value, ast.BoolOp):
            return next(filter(None, (stored(v, q) for v in value.values)), "")
        if isinstance(value, ast.Call):
            return chain(value.func) or ""
        if isinstance(value, ast.Name):
            known = types.get(q + "." + value.id, "")
            return known or "=" + value.id
        return ""

    def holds(name, value):
        """The functions a dictionary or list keeps, to be picked from later."""
        if isinstance(value, ast.Dict):
            kept = value.values
        elif isinstance(value, (ast.List, ast.Tuple, ast.Set)):
            kept = value.elts
        else:
            return
        for i, item in enumerate(kept):
            for one in item.elts if isinstance(item, ast.Tuple) else [item]:
                found = chain(one)
                if not found or ")" in found or found == "None":
                    continue
                head, _, tail = found.partition(".")
                if head == "self":
                    head, tail = name.rpartition(".")[0], tail
                    if head not in bases:
                        continue
                else:
                    head = aliases.get(mod + "." + head, mod + "." + head)
                aliases.setdefault(f"{name}.{i}", ".".join(filter(None, [head, tail])))
                offers.add(name.rpartition(".")[2])

    def picks(node):
        """`HANDLERS[kind]`, `getattr(self, "on_" + kind)`: one of several."""
        if isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Load):
            return "ANY_OF", chain(node.value)
        if isinstance(node, (ast.For, ast.AsyncFor, ast.comprehension)):
            source = node.iter
            if isinstance(source, ast.Call):
                source = getattr(source.func, "value", None)
            return "ANY_OF", chain(source) if source else None
        if not isinstance(node, ast.Call):
            return None
        called = chain(node.func) or ""
        if called.endswith(".get") and node.args:
            return "ANY_OF", called[:-4]
        if called == "getattr" and len(node.args) > 1:
            owner, wanted = chain(node.args[0]), spelled(node.args[1])
            if owner and wanted.strip("*"):
                return "NAMED", f"{owner}.{wanted}"
        if called.rsplit(".", 1)[-1] in (
            "import_module",
            "import_string",
            "__import__",
        ):
            wanted = spelled(node.args[0]) if node.args else ""
            return ("NAMED", wanted) if wanted.strip("*.") else None
        return None

    def routes(node, scope, owner):
        """Addresses given by a call rather than a decorator."""
        called = (chain(node.func) or "").rsplit(".", 1)[-1]
        given = {k.arg: k.value for k in node.keywords}
        named = [*node.args]
        if called in ("add_api_route", "add_url_rule", "add_route", "Route"):
            place = named[0] if named else given.get("rule") or given.get("path")
            last = {"add_url_rule": 2}.get(called, 1)
            view = (
                given.get("view_func")
                or given.get("endpoint")
                or given.get("handler")
                or (named[last] if len(named) > last else None)
            )
        elif re.fullmatch(r"add_(get|post|put|patch|delete)", called):
            place, view = (named + [None, None])[:2]
            given["methods"] = ast.List([ast.Constant(called[4:].upper())])
        else:
            return
        while isinstance(view, ast.Call) and (chain(view.func) or "").endswith(
            "as_view"
        ):
            view = view.func.value
        target = chain(view) if view is not None else None
        if not (
            target
            and isinstance(place, ast.Constant)
            and isinstance(place.value, str)
            and place.value[:1] in ("", "/")
        ):
            return
        listed = getattr(given.get("methods"), "elts", [])
        verbs = [str(v.value) for v in listed if isinstance(v, ast.Constant)]
        head, _, tail = target.partition(".")
        if head == "self" and owner:
            known = owner
        else:
            # Named as this file sees it, through its imports.
            known = aliases.get(mod + "." + head, mod + "." + head)
        answers = ".".join(filter(None, [known, tail]))
        for verb in verbs or ["GET"]:
            made = add(
                "endpoint",
                f"{verb} {place.value}",
                scope.id,
                node.lineno,
                node.end_lineno,
                is_entry_point=True,
            )
            refs.append([made.qualname, "ROUTES_TO", answers, node.lineno])

    def gives(node, q):
        """Records what a function with no declared return type gives back."""
        if q in returns:
            return
        inner = [*node.body]
        found = set()
        while inner:
            at = inner.pop()
            if isinstance(at, (*DEFS, ast.Lambda)):
                continue
            if isinstance(at, (ast.Yield, ast.YieldFrom)):
                return
            if isinstance(at, ast.Return) and at.value is not None:
                value = at.value
                value = value.value if isinstance(value, ast.Await) else value
                if isinstance(value, ast.Constant) and value.value is None:
                    continue
                if isinstance(value, ast.Name) and value.id == "self":
                    found.add("Self")
                elif isinstance(value, ast.Call):
                    found.add(maker(value) or "")
                else:
                    named = isinstance(value, ast.Name)
                    results.append([q, value.id if named else ""])
                    return
            inner.extend(ast.iter_child_nodes(at))
        if len(found) == 1 and "" not in found:
            returns[q] = found.pop()

    def handed(value):
        """What an argument is, when its text can say so."""
        if isinstance(value, ast.Call):
            return (maker(value) or "") and maker(value) + "()"
        return chain(value) if isinstance(value, (ast.Name, ast.Attribute)) else ""

    def attribute(cls, name, found):
        key = cls + "." + name
        if not found:
            types.setdefault(key, "")
        elif found[0] == "@" and types.get(key):
            return
        elif types.get(key, "") in ("", found) or types[key][0] == "@":
            types[key] = found
        elif found[0] != "=":
            # Two different types: neither can be relied on.
            types[key] = "?"

    def visit(node, scope, cls):
        q = scope.qualname

        def ref(kind, target):
            refs.append([q, kind, target, getattr(node, "lineno", 1)])

        if isinstance(node, DEFS):
            kind = (
                "class"
                if isinstance(node, ast.ClassDef)
                else "method"
                if scope.kind == "class"
                else "function"
            )
            child = add(
                kind, q + "." + node.name, scope.id, node.lineno, node.end_lineno
            )
            child.metrics.complexity = 1 + sum(
                isinstance(
                    x,
                    (
                        ast.If,
                        ast.For,
                        ast.While,
                        ast.ExceptHandler,
                        ast.IfExp,
                        ast.comprehension,
                    ),
                )
                for x in ast.walk(node)
            )
            if kind == "class":
                if any(k.arg == "table" for k in node.keywords):
                    # class Hero(SQLModel, table=True)
                    tables[child.qualname] = node.name.lower()
                bases[child.qualname] = [ast.unparse(b) for b in node.bases]
                for b in bases[child.qualname]:
                    refs.append([child.qualname, "INHERITS", b, node.lineno])
            else:
                if node.returns:
                    returns[child.qualname] = ast.unparse(node.returns)
                a = node.args
                for arg in a.posonlyargs + a.args + a.kwonlyargs + [a.vararg, a.kwarg]:
                    if not arg or arg.arg in ("self", "cls") and not arg.annotation:
                        continue
                    name = child.qualname + "." + arg.arg
                    if arg.annotation:
                        declared.add(name)
                    # An untyped parameter is recorded too: it hides outer names.
                    types[name] = (
                        ast.unparse(arg.annotation)
                        if arg.annotation and arg not in (a.vararg, a.kwarg)
                        else ""
                    )
                if kind == "method" and unfinished(node):
                    outlines.add(child.qualname)
                gives(node, child.qualname)
                a = node.args
                takes = [x.arg for x in a.posonlyargs + a.args]
                own = [chain(x) for x in node.decorator_list]
                if kind == "method" and "staticmethod" not in own:
                    takes = takes[1:]
                params[child.qualname] = [takes, [x.arg for x in a.kwonlyargs]]
                for name, default in defaults(a):
                    if made := handed(default):
                        calls.append([q, child.qualname, [[name, made]]])
            for dec in node.decorator_list:
                # Whoever calls this goes through the decorator first. It is called
                # once, where the function is defined.
                applied = chain(dec.func if isinstance(dec, ast.Call) else dec)
                if applied:
                    refs.append([q, "MAYBE_CALLS", applied, dec.lineno])
                if applied and kind != "class":
                    refs.append([child.qualname, "PASSES", applied, dec.lineno])
                    if applied.rsplit(".", 1)[-1] in GETTERS and kind == "method":
                        getters.add(child.qualname)
                    if applied.rsplit(".", 1)[-1] in REGISTERS:
                        child.is_entry_point = True
                if not isinstance(dec, ast.Call):
                    continue
                verb = ast.unparse(dec.func).split(".")[-1]
                # Routes hang off an object and name a URL path, unlike
                # @patch("module.name") from unittest.mock.
                if (
                    verb in ("get", "post", "delete", "patch", "put", "route")
                    and isinstance(dec.func, ast.Attribute)
                    and dec.args
                    and isinstance(dec.args[0], ast.Constant)
                    and isinstance(dec.args[0].value, str)
                    and dec.args[0].value[:1] in ("", "/")
                ):
                    methods = [verb.upper()] if verb != "route" else ["GET"]
                    for kw in dec.keywords:
                        if kw.arg == "methods" and isinstance(
                            kw.value, (ast.List, ast.Tuple)
                        ):
                            methods = [
                                str(v.value)
                                for v in kw.value.elts
                                if isinstance(v, ast.Constant)
                            ]
                    for method in methods:
                        label = f"{method} {dec.args[0].value}"
                        ep = add(
                            "endpoint",
                            label,
                            scope.id,
                            dec.lineno,
                            dec.lineno,
                            is_entry_point=True,
                        )
                        refs.append(
                            [ep.qualname, "ROUTES_TO", child.qualname, dec.lineno]
                        )
            if kind == "class":
                for k in node.keywords:
                    # class Model(metaclass=meta.Model), read where the class is made.
                    visit(k.value, scope, cls)
            else:
                for name, line in given_back(node):
                    refs.append([child.qualname, "PASSES", name, line])
            for stmt in node.body:
                visit(stmt, child, child.qualname if kind == "class" else cls)
            return
        if isinstance(node, (ast.ImportFrom, ast.Import)):
            prefix = ""
            if isinstance(node, ast.ImportFrom):
                pkg = (
                    mod.split(".")
                    if path.endswith("/__init__.py")
                    # The project itself may be a package, with nothing above it.
                    else mod.split(".")[:-1]
                )
                parts = pkg[: len(pkg) - node.level + 1] if node.level else []
                prefix = ".".join(parts + ([node.module] if node.module else []))
            for alias in node.names:
                target = ".".join(filter(None, [prefix, alias.name]))
                local = alias.asname or alias.name.split(".")[0]
                if alias.name == "*":
                    # Which names that brings is known when that file was read too.
                    if scope.kind == "module":
                        stars.append(prefix)
                    aliases[q + ".*"] = target
                    ref("IMPORTS", prefix)
                    continue
                aliases[q + "." + local] = target if prefix or alias.asname else local
                ref("IMPORTS", target)
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for t in targets:
                held = chain(t)
                if held and held.startswith("self.") and cls:
                    held = cls + held[4:]
                elif held and "." not in held:
                    held = q + "." + held
                else:
                    held = None
                if held:
                    holds(held, node.value)
                if (
                    cls
                    and isinstance(t, ast.Attribute)
                    and isinstance(t.value, ast.Name)
                    and t.value.id == "self"
                ):
                    found = (
                        ast.unparse(node.annotation)
                        if isinstance(node, ast.AnnAssign)
                        else stored(node.value, q)
                    )
                    if found.startswith("="):
                        # An untyped parameter: what callers hand over may say.
                        found = f"@{q}.{found[1:]}"
                    attribute(cls, t.attr, found)
                if not isinstance(t, ast.Name):
                    continue
                if scope.kind == "module" and isinstance(node.value, ast.Name):
                    renamed[q + "." + t.id] = q + "." + node.value.id
                if scope.kind == "module" and t.id.isupper():
                    add(
                        "constant",
                        q + "." + t.id,
                        scope.id,
                        node.lineno,
                        node.end_lineno,
                    )
                if (
                    isinstance(node.value, ast.Call)
                    and ast.unparse(node.value.func).split(".")[-1] == "Table"
                    and node.value.args
                    and isinstance(node.value.args[0], ast.Constant)
                ):
                    tables[q + "." + t.id] = str(node.value.args[0].value)
                if isinstance(node, ast.AnnAssign):
                    types[q + "." + t.id] = ast.unparse(node.annotation)
                elif q + "." + t.id in declared:
                    pass  # a parameter keeps the type it was declared with
                elif isinstance(node.value, ast.Call):
                    types[q + "." + t.id] = chain(node.value.func) or ast.unparse(
                        node.value.func
                    )
                elif scope.kind in ("function", "method"):
                    other = chain(node.value)
                    types.setdefault(q + "." + t.id, "=" + other if other else "")
                if (
                    cls
                    and t.id == "__tablename__"
                    and isinstance(node.value, ast.Constant)
                ):
                    tables[cls] = str(node.value.value)
                if scope.kind == "class" and scope.name == "Meta":
                    # Django: a table name of its own, or no table at all.
                    model = q.rpartition(".")[0]
                    if t.id == "db_table" and isinstance(node.value, ast.Constant):
                        tables[model] = str(node.value.value)
                    elif t.id == "abstract" and ast.unparse(node.value) == "True":
                        tables[model] = ""
        for value, method in hidden(node):
            note = (q, value, method)
            if note not in said:
                said.add(note)
                at = getattr(node, "lineno", 0) or node.iter.lineno
                refs.append([q, "HIDDEN", value + " " + method, at])
        if isinstance(node, ast.Attribute):
            read = chain(node)
            if read and (q, read) not in said:
                said.add((q, read))
                ref("ATTRIBUTE", read)
        if isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                if isinstance(item.optional_vars, ast.Name) and isinstance(
                    item.context_expr, ast.Call
                ):
                    made = chain(item.context_expr.func)
                    if made:
                        types[q + "." + item.optional_vars.id] = "~" + made
        if isinstance(node, (ast.For, ast.AsyncFor, ast.comprehension)):
            if isinstance(node.target, ast.Name):
                source_of = chain(node.iter)
                types.setdefault(
                    q + "." + node.target.id, "*" + source_of if source_of else ""
                )
        if (
            isinstance(node, ast.If)
            and "__name__" in ast.unparse(node.test)
            and "__main__" in ast.unparse(node.test)
        ):
            scope.is_entry_point = True
        how, chosen = picks(node) or ("", "")
        if chosen and (
            how == "NAMED"
            or chosen.rpartition(".")[2] in offers
            or mod + "." + chosen.partition(".")[0] in aliases
        ):
            ref(how, chosen)
        if isinstance(node, ast.Call):
            routes(node, scope, cls)
            queued = chain(node.func) or ""
            if queued.endswith((".delay", ".apply_async")):
                # Celery runs the function itself, a little later.
                ref("MAYBE_CALLS", queued.rpartition(".")[0])
            target = ast.unparse(node.func)
            if (
                path.endswith("urls.py")
                and target.rsplit(".", 1)[-1] in {"path", "re_path", "url"}
                and len(node.args) > 1
                and isinstance(node.args[0], ast.Constant)
                and (view := routed(node.args[1]))
            ):
                # The view is named as this file sees it, through its imports.
                head, _, tail = view.partition(".")
                known = aliases.get(mod + "." + head, mod + "." + head)
                endpoint = add(
                    "endpoint",
                    "ANY /" + str(node.args[0].value).lstrip("/"),
                    scope.id,
                    node.lineno,
                    node.end_lineno,
                    is_entry_point=True,
                )
                refs.append(
                    [
                        endpoint.qualname,
                        "ROUTES_TO",
                        ".".join(filter(None, [known, tail])),
                        node.lineno,
                    ]
                )
            # For a method, drop the arguments of earlier calls: make(a).save.
            named = isinstance(node.func, ast.Attribute) and chain(node.func)
            itself = maker(node)
            if said_as := (named or itself or ""):
                given = [[i, handed(a)] for i, a in enumerate(node.args)]
                given += [[k.arg, handed(k.value)] for k in node.keywords if k.arg]
                starred = any(isinstance(a, ast.Starred) for a in node.args)
                given = [p for p in given if p[1] and p[1] != "None"]
                if given and not starred:
                    calls.append([q, said_as, given])
            ref("CALLS", itself if itself in OWN else named or target)
            given_away = [*node.args, *(k.value for k in node.keywords)]
            if path.endswith("urls.py"):
                # Routes name their views, which ROUTES_TO already records.
                given_away = []
            for given in given_away:
                # A function handed over to be run later: submit(notify, flip).
                passed = isinstance(given, (ast.Name, ast.Attribute)) and chain(given)
                if passed and q + "." + passed.partition(".")[0] not in types:
                    ref("PASSES", passed)
            method = target.split(".")[-1]
            manager = re.search(r"\.(objects|query)\.", target)
            if manager:
                ref(
                    "DATA_WRITE" if method in ORM_WRITES else "DATA_READ",
                    target[: manager.start()],
                )
            elif method in ("save", "delete") and named:
                # What the object is decides whether this reaches a table.
                ref("DATA_SAVE", named.rpartition(".")[0])
            if (
                method == "execute"
                and node.args
                and isinstance(node.args[0], ast.Constant)
            ):
                for access, table in table_access(str(node.args[0].value)):
                    ref(access, "table:" + table)
            if method in ("add", "query", "select") and node.args:
                ref(
                    "DATA_WRITE" if method == "add" else "DATA_READ",
                    ast.unparse(node.args[0]),
                )
            if (
                target.startswith(("httpx.", "requests."))
                and node.args
                and isinstance(node.args[0], ast.Constant)
            ):
                host = urlsplit(str(node.args[0].value)).hostname
                if host:
                    ref("HTTP_CALLS", "host:" + host)
        for child in ast.iter_child_nodes(node):
            visit(child, scope, cls)

    visit(tree, root, None)
    named = {s.qualname for s in symbols if s.kind in ("function", "class")}
    for name, other in renamed.items():
        # make = _default_make, perhaps as one of two choices, is a second name.
        if name not in named and other in named:
            aliases.setdefault(name, other)
    given = {}
    for q, name in results:
        # `return found`, where `found` was given a value that says what it is.
        given.setdefault(q, set()).add(types.get(f"{q}.{name}", ""))
    for q, texts in given.items():
        if len(texts) == 1 and re.fullmatch(r"[\w.()]+", text := texts.pop()):
            returns.setdefault(q, text)
    # Radon's block scores handle boolean expressions and comprehensions.
    scores = {(b.lineno, b.name): b.complexity for b in cc_visit_ast(tree)}
    for s in symbols:
        s.metrics.complexity = scores.get((s.start_line, s.name), s.metrics.complexity)
    return {
        "nodes": [n.model_dump() for n in symbols],
        "refs": refs,
        "aliases": aliases,
        "types": types,
        "returns": returns,
        "bases": bases,
        "tables": tables,
        "getters": sorted(getters),
        "unfinished": sorted(outlines),
        "params": params,
        "calls": calls,
        "stars": stars,
        "offered": offered(tree),
    }


def offered(tree):
    """The names in `__all__`, or None if a file has none that can be read."""
    found = None
    for node in tree.body:
        if isinstance(node, ast.AugAssign):
            targets, more = [node.target], True
        elif isinstance(node, ast.Assign):
            targets, more = node.targets, False
        else:
            continue
        if not any(isinstance(t, ast.Name) and t.id == "__all__" for t in targets):
            continue
        try:
            names = ast.literal_eval(node.value)
        except ValueError:
            return None  # put together while it runs
        if not all(isinstance(n, str) for n in names):
            return None
        found = [*(found or []), *names] if more else [*names]
    return found


ADAPTERS = registry(parse_python)


def safe_parse(item):
    try:
        return ADAPTERS[suffix(item[0])](item), None
    except (ValueError, SyntaxError, RecursionError) as exc:
        return None, str(exc)


def ignored(root):
    """Whether an enclosing repository ignores this folder, as it does uploads."""
    return (
        subprocess.run(
            ["git", "-C", str(root), "check-ignore", "-q", "."],
            check=False,
            capture_output=True,
        ).returncode
        == 0
    )


def candidates(root):
    """The project's own files: not ignored, generated or bundled libraries.

    With them come the source files in folders that are left out.
    """
    files, left = listed(root)
    # Foundry keeps downloaded Solidity libraries in lib, beside its settings.
    bundled = {
        str(Path(p).with_name("lib")) + "/"
        for p in files
        if Path(p).name == "foundry.toml"
    }
    return [p for p in files if not any(p.startswith(b) for b in bundled)], left


def listed(root):
    scan = (
        None
        if os.getenv("VERCEL")
        else subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--show-toplevel"],
            check=False,
            capture_output=True,
            text=True,
        )
    )
    if scan and scan.returncode == 0 and not ignored(root):
        files = (
            subprocess.check_output(
                [
                    "git",
                    "-C",
                    str(root),
                    "ls-files",
                    "-co",
                    "--exclude-standard",
                    "-z",
                    "--",
                    ".",
                ]
            )
            .decode(errors="surrogateescape")
            .split("\0")
        )
        files = {p for p in files if p}
        own = {p for p in files if not SKIP.intersection(Path(p).parts)}
        return sorted(own), beside(root, files - own)
    import pathspec

    ignore = root / ".gitignore"
    spec = pathspec.GitIgnoreSpec.from_lines(
        ignore.read_text(errors="replace").splitlines() if ignore.is_file() else []
    )
    files = []
    for directory, dirs, names in os.walk(root):
        dirs[:] = sorted(set(dirs) - SKIP)
        files.extend(str((Path(directory) / n).relative_to(root)) for n in names)
    files = sorted(p for p in files if not spec.match_file(p))
    return files, beside(root, passes=lambda p: not spec.match_file(p))


def cache_key(path, source):
    return hashlib.sha256((VERSION + "\0" + path + "\0" + source).encode()).hexdigest()


def stand_ins(graph, chunks, bases, inference, byq, link):
    """Join a function that is only declared to those that carry it out.

    Calls through an interface end at the declaration, so without this step a change
    to the class behind it would seem to affect nobody.
    """
    below = {}
    for child in bases:
        for parent in inference.lineage(child):
            if parent != child:
                below.setdefault(parent, set()).add(child)
    named = {}
    for n in graph.nodes.values():
        if n.kind == "class" and n.lang == "sol":
            named.setdefault(n.name, []).append(n.qualname)
    for c in chunks.values():
        for outline in c.get("outlines", []):
            owner, _, member = outline.rpartition(".")
            behind = below.get(owner, set())
            name = owner.rpartition(".")[2]
            if not behind and re.match("I[A-Z]", name):
                # A contract seldom says that it answers to IVault; its name does.
                same = named.get(name[1:], [])
                behind = same if len(same) == 1 else []
            for child in sorted(behind):
                done = byq.get(f"{child}.{member}")
                if done and outline in byq and done.id != byq[outline].id:
                    link(
                        byq[outline],
                        done,
                        "CALLS",
                        byq[outline].start_line,
                        "heuristic",
                    )


class Contracts:
    """Ties a call from a website, script or test to the smart contract it names."""

    def __init__(self, graph, state, link):
        self.graph = graph
        self.link = link
        self.state = state
        self.found = set()
        self.offered = {}
        for n in graph.nodes.values():
            if n.lang == "sol" and n.is_entry_point and n.kind == "method":
                self.offered.setdefault(n.name, []).append((n.qualname, n.id))
        for q in state:
            # A public variable can be asked for by its name.
            self.offered.setdefault(q.rpartition(".")[2], []).append((q, ""))

    def touch(self, src, q, kind, line, res="exact"):
        made = symbol("table", "sol", "", self.state[q], layer="data")
        made = self.graph.nodes.setdefault(made.id, made)
        kind = "READS" if kind == "STATE_READ" else "WRITES"
        self.link(src, made, kind, line, res)

    def call(self, src, target, line):
        name, *hints = target.split()
        choices = self.offered.get(name, [])
        if not choices:
            return
        said = [re.sub(r"\W|_|abi$|address$", "", h.lower()) for h in hints]
        said = [h for h in said if len(h) > 2]

        def fits(q):
            contract = q.split(".")[-2].lower()
            return any(h in contract or contract in h for h in said)

        close = [c for c in choices if fits(c[0])]
        if not close and len(choices) == 1 and len(name) > 5 and src.layer == "test":
            close = choices
        if len({q.rpartition(".")[0] for q, _ in close}) != 1:
            return
        q, key = close[0]
        if key:
            self.link(src, self.graph.nodes[key], "CALLS", line, "heuristic")
        else:
            self.touch(src, q, "STATE_READ", line, "heuristic")
        self.found.add((src.id, name, line))

    def answered(self, src, target, line):
        return (src.id, target.rpartition(".")[2], line) in self.found


def index(root, persist=True, given=None, passing=()):
    """Read a project into a graph.

    `given` is a graph whose sources and settings are read instead of the folder, so
    that a draft can be tried without writing it anywhere. What is read from the
    `passing` files is not remembered for the next time.
    """
    import json

    from ..models import Node
    from .incremental import fast_update, remember, revision

    if given is None:
        root = Path(root).resolve(strict=True)
        if not root.is_dir():
            raise ValueError("Choose a directory")
    else:
        root, persist = Path("/") / given.name, False
    start = time.perf_counter()
    graph = Graph(
        id=hashlib.sha256(str(root).encode()).hexdigest()[:16],
        name=root.name,
        version=VERSION,
    )
    chunks = {}
    pending = []
    paths, left = candidates(root) if given is None else ([], [])
    graph.skipped = tally(paths, ADAPTERS)
    if given is None:
        graph.readme_path, graph.readme = introduction(root, paths)
        graph.aside, graph.errors = set_aside(root, paths, left, ADAPTERS)
    else:
        graph.id, graph.origin = given.id, given.origin
        graph.readme_path, graph.readme = given.readme_path, given.readme
        graph.sources, graph.skipped = dict(given.sources), dict(given.skipped)
        graph.aside = given.aside
    with db() as conn:
        for path in paths:
            f = root / path
            if (
                suffix(path) not in ADAPTERS
                or f.is_symlink()
                or not f.resolve().is_relative_to(root)
                or not f.is_file()
                or f.stat().st_size > LARGEST
            ):
                continue
            try:
                source = read(f)
            except (UnicodeError, OSError) as exc:
                graph.errors.append(f"{path}: {exc}")
                continue
            graph.sources[path] = source
        if persist and not graph.sources:
            # Nothing to draw. A map made earlier stays, as the files may come back.
            listed = "select 1 from repos where id=?"
            if conn.execute(listed, (graph.id,)).fetchone():
                return graph
        database = conn.execute("pragma database_list").fetchone()[2]
        identity = (database, graph.id)
        commit = revision(root) if persist else ""
        if persist:
            result = fast_update(
                conn, identity, commit, graph, root, start, safe_parse, cache_key
            )
            if result is not None:
                return result
        for path, source in graph.sources.items():
            key = cache_key(path, source)
            cached = conn.execute(
                "select value from parsed where hash=?", (key,)
            ).fetchone()
            if cached:
                chunks[path] = json.loads(cached[0])
            else:
                pending.append((path, source, key))
        items = [(p, s) for p, s, _ in pending]
        pool = (
            ProcessPoolExecutor(max_workers=min(6, os.cpu_count() or 1))
            if len(items) > 40 and not os.getenv("VERCEL")
            else None
        )
        try:
            for (path, _, key), (chunk, error) in zip(
                pending,
                pool.map(safe_parse, items, chunksize=16)
                if pool
                else map(safe_parse, items),
            ):
                if error:
                    graph.errors.append(f"{path}: {error}")
                    continue
                chunks[path] = chunk
                if path in passing:
                    continue
                conn.execute(
                    "insert or replace into parsed values(?,?)",
                    (key, json.dumps(chunk)),
                )
        finally:
            if pool:
                pool.shutdown()
        graph.timings["parse"] = time.perf_counter() - start
        byq = {}
        aliases = {}
        types = {}
        bases = {}
        tables = {}
        returns = {}
        state = {}
        graph.settings = (
            settings(root, paths) if given is None else dict(given.settings)
        )
        connect(chunks, graph.sources, graph.settings)
        from_tables(chunks)
        for path, c in sorted(chunks.items()):
            state.update(c.get("state", {}))
            returns.update(c.get("returns", {}))
            tests = layer(path) == "test"
            for raw in c["nodes"]:
                n = Node(**raw)
                if tests:  # wherever the parser would place it by its content
                    n.layer = "test"
                graph.nodes[n.id] = n
                byq[n.qualname] = n
            for target, key in [
                (aliases, "aliases"),
                (types, "types"),
                (bases, "bases"),
                (tables, "tables"),
            ]:
                target.update(c[key])

        wildcards, known_as = {}, {}
        for c in chunks.values():
            wildcards.update(c.get("wildcards", {}))
        for path, c in sorted(chunks.items()):
            if not path.endswith(".py"):
                continue
            canonical = module(path)
            parts = canonical.split(".")
            folders = path.split("/")[:-1]
            depth = len(folders)
            while depth and "/".join(folders[:depth]) + "/__init__.py" in graph.sources:
                depth -= 1
            if not depth and "__init__.py" in graph.sources:
                importable = ".".join([root.name, *parts])
                if path == "__init__.py":
                    importable = root.name
            elif depth:
                importable = ".".join(parts[depth:])
            else:
                continue
            known_as[path] = importable
            for raw in c["nodes"]:
                q = raw["qualname"]
                if raw["kind"] == "endpoint" or not (
                    q == canonical or q.startswith(canonical + ".")
                ):
                    continue
                other = importable + q[len(canonical) :]
                byq.setdefault(other, graph.nodes[raw["id"]])
                if q in bases:
                    bases.setdefault(other, bases[q])
                if q in tables:
                    tables.setdefault(other, tables[q])
                if q in c.get("returns", {}):
                    returns.setdefault(other, returns[q])
            for name, value in c["aliases"].items():
                if name.startswith(canonical + "."):
                    aliases.setdefault(importable + name[len(canonical) :], value)

        def enclosing_class(q):
            while q:
                if q in bases:
                    return q
                q = q.rpartition(".")[0]
            return None

        def lookup(scope, name):
            head, _, tail = name.partition(".")
            parts = scope.split(".")
            for i in range(len(parts), 0, -1):
                prefix = ".".join(parts[:i]) + "."
                if prefix + head in aliases:
                    return ".".join(filter(None, [aliases[prefix + head], tail]))
                if prefix + name in byq:
                    return prefix + name
            return name

        def follow(name):
            """Follow re-exports such as `from .fields import CharField`."""
            for _ in range(5):
                if name in byq:
                    break
                head, _, tail = name.rpartition(".")
                if name in aliases and aliases[name] != name:
                    name = aliases[name]
                elif head in aliases and aliases[head] != head:
                    name = aliases[head] + "." + tail
                else:
                    break
            return name

        def imported(path, name):
            """What an import in a Python file means, from its whole address.

            Looked up as any other name, `from app import app` would find itself.
            """
            parts = path.split("/")[:-1]
            homes = [parts[:i] for i in range(len(parts), -1, -1)]
            packages = [p for p in homes if "/".join([*p, "__init__.py"]) in chunks]
            # A script also finds the files beside it. In a package the whole address
            # is needed, but some run the files of one as scripts. Only what comes with
            # Python is never meant then: `types` is not the types.py of a package.
            homes = [p for p in homes if p not in packages]
            if name.partition(".")[0] not in sys.stdlib_module_names:
                homes += packages
            for home in homes:
                found = follow(".".join([*home, name]))
                if found in byq:
                    return found
            return name

        offers = {}

        def offered_by(path):
            """What `from here import *` brings, by name, through any number of files.

            A package often passes on all of its parts in this way.
            """
            if path in offers:
                return offers[path]
            offers[path] = {}  # two files that import each other
            c, home = chunks[path], module(path) + "."
            brought = {}
            for star in c.get("stars", ()):
                there = byq.get(imported(path, star))
                if there and there.path != path and there.path in chunks:
                    if there.path.endswith(".py"):
                        brought.update(offered_by(there.path))
            own = {
                name[len(home) :]: name
                for name in [*(n["qualname"] for n in c["nodes"]), *c["aliases"]]
                if name.startswith(home) and "." not in name[len(home) :]
            }
            # What a file says itself goes before what comes with a star.
            for name in brought.keys() - own.keys():
                for at in {module(path), known_as.get(path, module(path))}:
                    aliases.setdefault(f"{at}.{name}", brought[name])
            held, listed = brought | own, c.get("offered")
            offers[path] = (
                {n: q for n, q in held.items() if not n.startswith("_") and n != "*"}
                if listed is None
                else {n: held[n] for n in listed if n in held}
            )
            return offers[path]

        for path, c in sorted(chunks.items()):
            if c.get("stars") and path.endswith(".py"):
                offered_by(path)

        edges = {}

        def link(a, b, kind, line, res="exact"):
            key = (a.id, b.id, kind)
            snippet = lines_by_path.get(a.path, [])
            ev = Evidence(
                path=a.path,
                line=line,
                snippet=snippet[line - 1].strip()[:350]
                if 0 < line <= len(snippet)
                else "",
            )
            if key not in edges:
                edges[key] = Edge(
                    id=hashlib.sha256(repr(key).encode()).hexdigest()[:20],
                    src=a.id,
                    dst=b.id,
                    kind=kind,
                    confidence=0.4
                    if res == "unresolved"
                    else 0.7
                    if res == "heuristic"
                    else 1,
                    resolution=res,
                    evidence=[ev],
                )
            elif ev not in edges[key].evidence:
                edges[key].evidence.append(ev)
                edges[key].weight += 1

        lines_by_path = {p: s.splitlines() for p, s in graph.sources.items()}
        inference = Inference(byq, types, returns, bases, wildcards, lookup, follow)
        for q in list(bases):
            # An ORM class is its table: Django names it app_model, Flask model.
            n = byq.get(q)
            if q in tables or not n or n.lang != "py" or n.layer == "test":
                continue
            above = [*inference.lineage(q)][1:]
            if any(b.endswith(DJANGO_MODEL) for b in above):
                folders = [p for p in n.path.split("/")[:-1] if p != "models"]
                app = folders[-1] if folders else root.name
                tables[q] = f"{app}_{n.name}".lower()
            elif any(b not in byq and b.endswith(".Model") for b in above):
                tables[q] = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", n.name).lower()
        getters = {q for c in chunks.values() for q in c.get("getters", [])}
        unfinished = {q for c in chunks.values() for q in c.get("unfinished", [])}
        # The same method can be known by a longer and a shorter module name.
        getters |= {q for q, n in byq.items() if n.qualname in getters}
        unfinished |= {q for q, n in byq.items() if n.qualname in unfinished}
        inference.getters = getters
        read_as_value = {q.rpartition(".")[2] for q in getters}
        operators = {n.name for n in byq.values() if n.kind == "method" and implicit(n)}
        heirs = {}
        for child in bases:
            if child in byq and byq[child].lang == "py":
                child = byq[child].qualname
                for parent in inference.lineage(child):
                    if parent in byq and parent != child:
                        heirs.setdefault(byq[parent].id, set()).add(child)

        def learn():
            """Gives untyped parameters the class that every known caller hands over."""
            takes = {}
            for c in chunks.values():
                takes.update(c.get("params", {}))
            open_ones = {}
            for q, (places, named) in takes.items():
                for name in [*places, *named]:
                    if types.get(f"{q}.{name}") == "":
                        open_ones.setdefault(q, set()).add(name)
            for _ in range(ROUNDS):
                seen = {}
                for path, c in sorted(chunks.items()):
                    inference.module, inference.java = module(path), False
                    inference.closures = True
                    for q, said, given in c.get("calls", []):
                        found = enclosing_class(q) if said in OWN else None
                        found = found or inference.callee(q, said, 0)
                        dst = byq.get(found) if found else None
                        if dst and dst.kind == "class":
                            dst = byq.get(inference.member(dst.qualname, "__init__"))
                        if not dst or dst.qualname not in open_ones:
                            continue
                        places, wanted = takes[dst.qualname][0], open_ones[dst.qualname]
                        skip = dst.kind == "method" and given[0] == [0, "self"]
                        for at, said_as in given:
                            if isinstance(at, int):
                                at -= skip
                                if not 0 <= at < len(places):
                                    continue
                                at = places[at]
                            if at not in wanted:
                                continue
                            made = inference.walk(q, said_as.split("."), 0)
                            if made in byq and made in bases:
                                kept = seen.setdefault(f"{dst.qualname}.{at}", set())
                                kept.add(byq[made].qualname)
                grown = False
                for key, made in seen.items():
                    text = "#" + sorted(made)[0]
                    if len(made) > 1:
                        # Several classes: what they have in common, if anything.
                        lines = [[*inference.lineage(m)] for m in sorted(made)]
                        shared = [
                            k
                            for k in lines[0]
                            if k in byq and all(k in other for other in lines[1:])
                        ]
                        text = "^" + shared[0] if shared else ""
                    if types.get(key) != text:
                        types[key] = text
                        grown = True
                if not grown:
                    break

        def versions(owner, name, itself, caller=None):
            """What `name` can be on an `owner`, with the versions of its subclasses.

            A value declared as an `owner` is taken to be just that, unless the class
            leaves the method to others. `self` may always be one of its subclasses,
            except one that has its own version of the calling method.
            """
            first = inference.member(owner, name)
            own = byq.get(first)
            open_ended = not own or first in unfinished
            found = {}
            if own and own.kind in ("method", "class", "function"):
                found[own.id] = own
            if (itself or open_ended) and owner in byq:
                others = {}
                for heir in sorted(heirs.get(byq[owner].id, ())):
                    if caller and caller.parent_id == byq[owner].id:
                        mine = byq.get(inference.member(heir, caller.name))
                        if mine and mine.id != caller.id and mine.id not in onward:
                            continue
                    if byq[heir].layer == "test" != byq[owner].layer:
                        continue  # a stand-in that only the tests use
                    other = byq.get(inference.member(heir, name))
                    if other and other.kind == "method" and other.id not in found:
                        others[other.id] = other
                # Past this a method is a hook that anything may fill in.
                if len(others) <= MOST_VERSIONS:
                    found.update(others)
            if own and len(found) > 1:
                done = [n for n in found.values() if n.qualname not in unfinished]
                return own, done or [*found.values()]
            return own, [*found.values()]

        def value(q, path, said):
            """The class of a value used in `q`, when something states it."""
            inference.module, inference.java = module(path), False
            inference.closures = True
            made = inference.walk(q, said.split("."), 0)
            return made if made in bases else None

        def loose(q, said):
            """Whether a value is only known to be one of several related classes."""
            text = (inference.variable(q, said) or [""])[0]
            return text[:1] == "^"

        def answers(src, owner, name, line, itself, only=None):
            """Links a use of a method, by whatever name, to all it can run."""
            caller = src
            while caller.kind in ("function", "method") and caller.parent_id:
                above = graph.nodes.get(caller.parent_id)
                if not above or above.kind == "class":
                    break
                caller = above
            mine = caller if itself and caller.kind == "method" else None
            own, found = versions(owner, name, itself, mine)
            if only is not None:
                found = [n for n in found if n.qualname in only]
            for n in found:
                sure = n is own and own.qualname not in unfinished
                link(src, n, "CALLS", line, "exact" if sure else "heuristic")
            if own and own not in found and own.kind == "method":
                # The declaration still matters to whoever calls through it.
                link(src, own, "REFERS_TO", line)
            return bool(found)

        # Versions that also run the one they replace: super().save().
        onward = {
            byq[q].id
            for c in chunks.values()
            for q, kind, target, _ in c["refs"]
            if kind == "CALLS" and target == "super()." + q.rpartition(".")[2]
            if q in byq
        }
        learn()
        inner = {}
        for name in [*byq, *aliases]:
            inner.setdefault(name.rpartition(".")[0] + ".", set()).add(name)

        def under(prefix):
            """What an object or a dictionary holds, by name."""
            return sorted(inner.get(prefix, ()))

        def options(q, path, kind, target):
            """What a choice made at run time can come to, such as HANDLERS[kind]."""
            owner, _, wanted = target.rpartition(".")
            mine = list(inference.lineage(enclosing_class(q) or ""))
            if kind == "NAMED":
                # getattr(self, "on_" + kind) can be any function called on_….
                spelt = ".*".join(re.escape(p) for p in wanted.split("*"))
                if owner == "self":
                    places = mine
                else:
                    inference.closed(q, module(path), "")
                    found = inference.walk(q, owner.split("."), 0)
                    places = inference.lineage(found or follow(lookup(q, owner)))
                return [
                    n
                    for p in places
                    for n in under(p + ".")
                    if re.fullmatch(spelt, n[len(p) + 1 :])
                ]
            if target.startswith("self."):
                places = [c + target[4:] for c in mine]
            else:
                parts = q.split(".")
                places = [
                    ".".join([*parts[:i], target]) for i in range(len(parts), 0, -1)
                ]
                places.append(follow(lookup(q, target)))
            held = next((p for p in places if under(p + ".")), None)
            # A class is not a collection, though its members are listed the same way.
            if held in byq and byq[held].kind in ("class", "module", "function"):
                return []
            return under(held + ".") if held else []

        by_address = {module(p) for p in chunks if not p.endswith(".py")}
        contracts = Contracts(graph, state, link)
        asked = []

        def handed_over(name):
            """What an import by address gives, however the file says it."""
            for part in ("default", ""):
                for mod in (name, name.rpartition(".")[0]):
                    if mod not in by_address:
                        continue
                    rest = name[len(mod) + 1 :]
                    for found in (
                        ".".join(filter(None, [mod, part, rest])),
                        ".".join(filter(None, [mod, rest.removeprefix("default.")])),
                    ):
                        found = follow(found)
                        if found in byq and byq[found].kind != "module":
                            return found
            # A member of something passed on: import api from "./api"; api.get()
            head, _, last = name.rpartition(".")
            found = follow(head) + "." + last if head else name
            if last == "default" and head in by_address:
                return head  # a file that is run as a whole, such as a worker
            return found if found in byq else name

        for path, c in sorted(chunks.items()):
            local = {n["qualname"]: graph.nodes[n["id"]] for n in c["nodes"]}
            braces = path.endswith(script.SUFFIXES)
            solid = path.endswith(SOLIDITY)
            kits = {t for _, k, t, _ in c["refs"] if k == "IMPORTS"}
            picked = set()
            stored = set()
            # What is said of a name in another way too, such as calling it.
            told = {t for _, k, *t in c["refs"] if k != "ATTRIBUTE" for t in [tuple(t)]}
            for q, kind, target, line in sorted(
                c["refs"], key=lambda r: r[1] not in ("ANY_OF", "NAMED")
            ):
                src = local[q]
                # A COBOL program named by a variable: what the code puts into it.
                held = target.startswith("held:")
                if held:
                    _, target, put = target.split(":")
                written = target
                if kind == "ATTRIBUTE":
                    said, _, name = target.rpartition(".")
                    if name in read_as_value and (owner := value(q, path, said)):
                        wide = said in SELF or loose(q, said)
                        answers(src, owner, name, line, wide, getters)
                    elif path.endswith(".py") and (target, line) not in told:
                        # A function or class of another file, used without a call:
                        # PARSERS = {"java": java.parse}, or except store.Newer.
                        home, dst = lookup(q, said), byq.get(follow(lookup(q, target)))
                        owner = byq.get(follow(home))
                        if (
                            dst
                            and owner
                            and owner.kind == "module"
                            and dst.path != path
                            and dst.kind in ("function", "class")
                        ):
                            link(src, dst, "REFERS_TO", line)
                    continue
                if kind == "HIDDEN":
                    said, name = target.split(" ")
                    if name in operators and (owner := value(q, path, said)):
                        if name == "__bool__" and owner + "." + name not in byq:
                            name = "__len__"
                        wide = said in SELF or loose(q, said)
                        answers(src, owner, name, line, wide)
                    continue
                if (
                    kind in ("CALLS", "MAYBE_CALLS")
                    and path.endswith(".py")
                    and "." in target
                ):
                    said, _, name = target.rpartition(".")
                    if said in SELF or loose(q, said):
                        owner = value(q, path, said)
                        if owner and answers(src, owner, name, line, True):
                            continue
                if target in OWN and (owner := enclosing_class(q)):
                    target = owner
                if kind == "REQUESTS":
                    asked.append((src, target, line))
                    continue
                if kind == "CONTRACT":
                    contracts.call(src, target, line)
                    continue
                if kind in ("ANY_OF", "NAMED"):
                    for name in options(q, path, kind, target):
                        dst = byq.get(follow(name))
                        if dst and dst.kind in (
                            "function",
                            "method",
                            "class",
                            "module",
                        ):
                            how = "IMPORTS" if dst.kind == "module" else "CALLS"
                            link(src, dst, how, line, "heuristic")
                            picked |= {src.id, (src.id, line)}
                    continue
                if kind in ("STATE_READ", "STATE_WRITE"):
                    for owner in inference.lineage(enclosing_class(q) or ""):
                        if owner + "." + target in state:
                            contracts.touch(src, owner + "." + target, kind, line)
                            break
                    continue
                cls = (
                    enclosing_class(q)
                    if target.startswith(("self.", "cls.", "super()."))
                    else None
                )
                # With no listed parent, super() is not this class itself.
                if cls and (not target.startswith("super().") or bases[cls]):
                    owner = (
                        lookup(cls, bases[cls][0])
                        if target.startswith("super().")
                        else cls
                    )
                    target = owner + "." + target.split(".", 1)[1]
                head, _, tail = target.partition(".")
                typ = types.get(q + "." + head)
                if (braces or solid) and typ and not re.fullmatch(r"[\w.$]+", typ):
                    typ = ""  # a list or a map, whose methods are the language's
                if (
                    typ
                    and typ[0] not in "~*=?@#^"
                    and (tail or kind.startswith("DATA_"))
                ):
                    target = ".".join(filter(None, [lookup(q, typ), tail]))
                address = kind == "IMPORTS" and path.endswith(".py")
                if address:
                    target = written
                    resolved = imported(path, target)
                else:
                    resolved = follow(lookup(q, target))
                if resolved not in byq and target and not address:
                    # `use module` and wildcard imports bring names into scope.
                    for prefix in wildcards.get(q) or wildcards.get(
                        q.rpartition(".")[0], []
                    ):
                        candidate = lookup(q, prefix) + "." + resolved
                        if candidate in byq:
                            resolved = candidate
                            break
                if resolved not in byq and kind in ("CALLS", "MAYBE_CALLS", "PASSES"):
                    found = inference.resolve(
                        q,
                        module(path) if path.endswith(".py") or braces else "",
                        written,
                        java=path.endswith(".java") or solid,
                        closures=braces or path.endswith(".py"),
                    )
                    resolved = found or resolved
                if resolved not in byq and kind == "CALLS" and path.endswith(".py"):
                    # A value that is called like a function: self.timer().
                    owner = "__call__" in operators and value(q, path, written)
                    if owner and answers(src, owner, "__call__", line, False):
                        continue
                if (
                    kind == "CALLS"
                    and path.endswith(".py")
                    and "." in written
                    and (resolved in unfinished or resolved not in byq)
                ):
                    # Declared as a base class that leaves the work to others.
                    said, _, name = written.rpartition(".")
                    owner = said != "super()" and value(q, path, said)
                    if owner and answers(src, owner, name, line, False):
                        continue
                if resolved not in byq and solid and "." not in target:
                    # A function that the contract inherits.
                    for owner in inference.lineage(enclosing_class(q) or ""):
                        if owner + "." + target in byq:
                            resolved = owner + "." + target
                            break
                if braces and (
                    resolved not in byq
                    or byq[resolved].kind == "module"
                    and kind != "IMPORTS"
                ):
                    resolved = handed_over(resolved)
                optional = kind in ("MAYBE_CALLS", "PASSES")
                passed = kind == "PASSES"
                if optional:
                    kind = "CALLS"
                    if resolved not in byq or byq[resolved].kind not in (
                        "function",
                        "method",
                    ):
                        continue
                    if passed:
                        kind = "REFERS_TO"
                if kind == "DATA_SAVE":
                    model = inference.model(q, module(path), written)
                    resolved = next(
                        (c for c in inference.lineage(model or "") if tables.get(c)),
                        "",
                    )
                    kind = "DATA_WRITE"
                if kind in ("ROWS_READ", "ROWS_WRITE"):
                    # db.order.create(…), where db is a Prisma client made elsewhere.
                    head, _, held = target.rpartition(".")
                    if "Prisma" in types.get(follow(lookup(q, head)), ""):
                        name = held[:1].upper() + held[1:]
                        table = symbol("table", "sql", "", name, layer="data")
                        table = graph.nodes.setdefault(table.id, table)
                        link(src, table, kind.replace("ROWS_", "") + "S", line)
                        stored.add((src.id, line))
                    continue
                if kind.startswith("DATA_"):
                    if resolved not in tables:
                        if resolved.endswith("()"):
                            resolved = resolved[:-2]
                        if resolved not in tables:
                            continue
                    if not tables[resolved]:
                        continue
                    target = "table:" + tables[resolved]
                    stored.add((src.id, line))
                    kind = "READS" if kind == "DATA_READ" else "WRITES"
                # Walk inherited methods only after exact lexical lookup.
                if resolved not in byq and "." in resolved:
                    owner, _, member = resolved.rpartition(".")
                    pending_bases = list(bases.get(owner, []))
                    seen_bases = set()
                    while pending_bases:
                        parent = lookup(owner, pending_bases.pop(0))
                        if parent in seen_bases:
                            continue
                        seen_bases.add(parent)
                        if parent + "." + member in byq:
                            resolved = parent + "." + member
                            break
                        pending_bases.extend(bases.get(parent, []))
                if resolved in bases and resolved not in byq and resolved in tables:
                    resolved = byq[resolved].qualname
                dst = byq.get(resolved)
                res = "import" if kind == "IMPORTS" and dst else "exact"
                if passed or held:
                    res = "heuristic"
                if not dst and kind == "CALLS":
                    star = aliases.get(module(path) + ".*")
                    if star and star[:-1] + target in byq:
                        dst = byq[star[:-1] + target]
                        res = "heuristic"
                if target.startswith("common:"):
                    dst = symbol("common_block", "f", "", target[7:], layer="data")
                if target.startswith(("table:", "host:")):
                    table = target.startswith("table:")
                    dst = symbol(
                        "table" if table else "external_api",
                        "sql" if table else "ext",
                        "",
                        target.split(":", 1)[1],
                        is_external=not table,
                        layer="data" if table else "external",
                    )
                if target.startswith("file:"):
                    lang = "f" if src.lang == "f" else "cbl"
                    dst = symbol("datafile", lang, "", target[5:], layer="data")
                if target.startswith("dynamic:"):
                    resolved = target[8:]
                    dst = None
                if (
                    not dst
                    and (braces or solid)
                    and kind not in ("IMPORTS", "HTTP_CALLS")
                ):
                    if (src.id, line) in stored and written.count("."):
                        continue  # said already, as reading or writing a table
                    if "()." in target or contracts.answered(src, target, line):
                        continue
                    if braces and script.builtin(written, resolved):
                        continue
                    head = written.split(".")[0].removesuffix("()")
                    known = kits | by_address
                    if (
                        braces
                        and head != written
                        and not any(resolved.startswith(k + ".") for k in known)
                        and (head == "self" or inference.closed(q, module(path), head))
                    ):
                        # A method of a value held here, of a kind nothing states.
                        continue
                    if solid and "." not in written and resolved == written:
                        # Most likely something its library contracts provide.
                        resolved = f"{enclosing_class(q) or module(path)}.{written}"
                    elif "." in written and (
                        solid or resolved.partition(".")[0] in by_address
                    ):
                        inference.closed(q, module(path), "")
                        inference.java = solid
                        maker = inference.walk(q, written.split(".")[:-1], 0) or ""
                        last = written.rpartition(".")[2]
                        kept = [f"{o}.{last}" for o in inference.lineage(maker)]
                        kept = [o for o in kept if o in state]
                        if kept:
                            # A public variable, read through its contract.
                            contracts.touch(src, kept[0], "STATE_READ", line)
                            continue
                        if maker:
                            # Made by a library: openapi-fetch.GET, not api.GET.
                            resolved = f"{maker}.{last}"
                        elif not written.startswith("self."):
                            resolved = written
                if not dst and kind == "CALLS" and src.lang == "py":
                    # What was picked at run time is linked to each of its choices.
                    if (src.id, line) in picked and re.search(
                        r"[\[(]|\.(get|import_module|import_string)$", written
                    ):
                        continue
                    if src.id in picked and f"{q}.{written}" in types:
                        continue
                    queued = re.fullmatch(r"(.+)\.(delay|apply_async)", written)
                    if queued and follow(lookup(q, queued[1])) in byq:
                        continue
                    # `a(x).b` acts on a result; the inner call is already recorded.
                    if ")." in target:
                        continue
                    head = target.split(".")[0]
                    # Builtins and literal methods are language, not dependencies.
                    if (
                        head in BUILTINS
                        and head not in aliases
                        or head[:1] in {"'", '"', "(", "[", "{"}
                    ):
                        continue
                if not dst and kind == "IMPORTS" and (braces or path.endswith(".py")):
                    # Something without a symbol of its own, such as `app = FastAPI()`.
                    # The file that it is imported from still has to load.
                    holder = resolved.rpartition(".")[0]
                    holder = imported(path, holder) if address else follow(holder)
                    holder = byq.get(holder)
                    if holder and holder.kind == "module" and holder.path != path:
                        dst, res = holder, "import"
                if not dst:
                    dst = symbol(
                        "external_api",
                        "ext",
                        "",
                        resolved,
                        is_external=True,
                        layer="external",
                    )
                    if target.startswith("dynamic:"):
                        dst.name += " (a variable)"
                    res = "unresolved"
                dst = graph.nodes.setdefault(dst.id, dst)
                if kind == "CALLS" and dst.kind == "class":
                    kind = "INSTANTIATES"
                link(src, dst, kind, line, res)
                if held and (said := lines_by_path[path][int(put) - 1 : int(put)]):
                    # The line that names the program, beside the one that starts it.
                    ev = Evidence(path=path, line=put, snippet=said[0].strip()[:350])
                    proof = edges[src.id, dst.id, kind].evidence
                    if ev not in proof:
                        proof.append(ev)
        stand_ins(graph, chunks, bases, inference, byq, link)
        from ..adapters.cobol import field_references

        field_references(graph, edges, link)
        link_requests(graph, link, asked)
        # Build domain/package/file ancestors and aggregate structural relationships.
        mods = {
            p: graph.nodes[c["nodes"][0]["id"]] for p, c in chunks.items() if c["nodes"]
        }
        community_graph = nx.Graph()
        community_graph.add_nodes_from(sorted(mods))
        for e in edges.values():
            a, b = graph.nodes[e.src], graph.nodes[e.dst]
            if a.path and b.path and a.path != b.path:
                community_graph.add_edge(a.path, b.path)
        groups = (
            nx.community.louvain_communities(community_graph, seed=42)
            if community_graph.number_of_edges()
            else [{p} for p in mods]
        )
        from collections import Counter

        folders = Counter(p.split("/")[0] for p in mods if "/" in p)
        folder_mode = sum(v >= 2 for v in folders.values()) >= 3
        for group in sorted(groups, key=min):
            fallback = mods[min(group)].qualname
            if fallback.endswith(".<file>"):
                fallback = Path(min(group)).stem
            for path in sorted(group):
                label = path.split("/")[0] if folder_mode else fallback
                d = symbol("domain", mods[path].lang, "", label)
                graph.nodes.setdefault(d.id, d)
                package = str(Path(path).parent)
                pkg = symbol(
                    "package",
                    mods[path].lang,
                    "",
                    label + "/" + package,
                    parent_id=d.id,
                    domain_id=d.id,
                )
                graph.nodes.setdefault(pkg.id, pkg)
                mod = mods[path]
                file = symbol(
                    "file",
                    mods[path].lang,
                    path,
                    path,
                    parent_id=pkg.id,
                    domain_id=d.id,
                    end_line=mod.end_line,
                )
                file.metrics = mod.metrics.model_copy()
                for region in [graph.nodes[d.id], graph.nodes[pkg.id]]:
                    region.metrics.sloc += mod.metrics.sloc
                    region.metrics.complexity += sum(
                        raw["metrics"]["complexity"] for raw in chunks[path]["nodes"]
                    )
                graph.nodes[file.id] = file
                mod.parent_id = file.id
                for raw in chunks[path]["nodes"]:
                    graph.nodes[raw["id"]].domain_id = d.id
        dag = nx.DiGraph()
        dag.add_nodes_from(graph.nodes)
        for e in edges.values():
            dag.add_edge(e.src, e.dst)
        entries = [
            n.id for n in graph.nodes.values() if n.is_entry_point and n.layer != "test"
        ]
        loaded = dag.copy()
        for n in graph.nodes.values():
            # A file is loaded, and its top level run, before anything in it is.
            home = mods.get(n.path)
            if home and home is not n and n.kind not in ("file", "package", "domain"):
                loaded.add_edge(n.id, home.id)
            if n.kind == "method" and implicit(n) and n.parent_id:
                loaded.add_edge(n.parent_id, n.id)
        outlines = set()
        for c in chunks.values():
            outlines.update(c.get("outlines", []))
            home = c["nodes"] and c["nodes"][0]["id"]
            for name in c.get("public", []):
                # What a published package offers is used by whoever installs it.
                if follow(name) in byq:
                    graph.nodes[home].is_entry_point = True
                    entries.append(byq[follow(name)].id)
        seen = (
            set(nx.multi_source_dijkstra_path_length(loaded, entries, weight=None))
            if entries
            else set()
        )
        for n in graph.nodes.values():
            n.metrics.fan_in = dag.in_degree(n.id)
            n.metrics.fan_out = dag.out_degree(n.id)
            n.metrics.test_refs = sum(
                graph.nodes[i].layer == "test" for i in dag.predecessors(n.id)
            )
            n.is_dead = (
                bool(entries)
                and n.kind in ("function", "method")
                and n.layer != "test"
                and not implicit(n)
                and n.id not in seen
                and n.qualname not in outlines
            )
            if n.parent_id:
                link(graph.nodes[n.parent_id], n, "CONTAINS", n.start_line)
        graph.edges = list(edges.values())
        if persist:
            from ..analysis.history import enrich

            enrich(root, graph)
            from .persistence import SQLiteStore

            SQLiteStore().save(conn, graph)
            graph.timings["total"] = time.perf_counter() - start
            saved = conn.execute(
                "insert or replace into repos values(?,?,?)",
                (graph.id, str(root), graph.model_dump_json()),
            )
            conn.commit()
            remember(identity, commit, saved.lastrowid, graph)
    return graph

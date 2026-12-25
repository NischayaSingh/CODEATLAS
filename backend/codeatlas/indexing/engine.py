"""Static indexing. Repository source is read as data and never imported."""

import ast
import builtins
import hashlib
import os
import re
import sqlite3
import subprocess
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

import networkx as nx
import tree_sitter_python
from radon.complexity import cc_visit_ast
from tree_sitter import Language, Parser

from ..adapters.registry import registry, suffix
from ..adapters.sql import table_access
from ..models import Edge, Evidence, Graph, symbol
from .coverage import tally
from .inference import Inference
from .webtests import link_requests

# Part of every cache key. Raise it when the analysis of unchanged code changes.
VERSION = "v18"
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
}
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
    return path[:-3].replace("/", ".").removesuffix(".__init__")


def implicit(node):
    """Constructors and dunder methods are called by the language itself."""
    parts = node.qualname.split(".")
    constructor = len(parts) > 1 and parts[-1] == parts[-2]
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


def parse_python(item):
    path, source = item
    parser = Parser(Language(tree_sitter_python.language()))
    if parser.parse(source.encode()).root_node.has_error:
        raise SyntaxError("Invalid Python syntax")
    tree = ast.parse(source)
    symbols = []
    refs = []
    aliases = {}
    types = {}
    returns = {}
    bases = {}
    tables = {}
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

    def attribute(cls, name, found):
        key = cls + "." + name
        if not found:
            types.setdefault(key, "")
        elif types.get(key, "") in ("", found):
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
                    if not arg or arg.arg in ("self", "cls"):
                        continue
                    name = child.qualname + "." + arg.arg
                    # An untyped parameter is recorded too: it hides outer names.
                    types[name] = (
                        ast.unparse(arg.annotation)
                        if arg.annotation and arg not in (a.vararg, a.kwarg)
                        else ""
                    )
            for dec in node.decorator_list:
                # Whoever calls this goes through the decorator first.
                applied = chain(dec.func if isinstance(dec, ast.Call) else dec)
                if applied and kind != "class":
                    refs.append([child.qualname, "MAYBE_CALLS", applied, dec.lineno])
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
                elif verb in ("command", "task"):
                    child.is_entry_point = True
            for stmt in node.body:
                visit(stmt, child, child.qualname if kind == "class" else cls)
            return
        if isinstance(node, (ast.ImportFrom, ast.Import)):
            prefix = ""
            if isinstance(node, ast.ImportFrom):
                pkg = (
                    mod.split(".")
                    if path.endswith("__init__.py")
                    else mod.split(".")[:-1]
                )
                parts = pkg[: len(pkg) - node.level + 1] if node.level else []
                prefix = ".".join(parts + ([node.module] if node.module else []))
            for alias in node.names:
                target = ".".join(filter(None, [prefix, alias.name]))
                local = alias.asname or alias.name.split(".")[0]
                aliases[q + "." + local] = target if prefix or alias.asname else local
                ref("IMPORTS", target)
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for t in targets:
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
                        # An untyped parameter says nothing about the attribute.
                        found = ""
                    attribute(cls, t.attr, found)
                if not isinstance(t, ast.Name):
                    continue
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
        if isinstance(node, ast.Call):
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
            ref("CALLS", named or target)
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
    }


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
    """The project's own files: not ignored, generated or bundled libraries."""
    files = listed(root)
    # Foundry keeps downloaded Solidity libraries in lib, beside its settings.
    bundled = {
        str(Path(p).with_name("lib")) + "/"
        for p in files
        if Path(p).name == "foundry.toml"
    }
    return [p for p in files if not any(p.startswith(b) for b in bundled)]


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
        return sorted({p for p in files if p and not SKIP.intersection(Path(p).parts)})
    import pathspec

    ignore = root / ".gitignore"
    spec = pathspec.GitIgnoreSpec.from_lines(
        ignore.read_text().splitlines() if ignore.is_file() else []
    )
    files = []
    for directory, dirs, names in os.walk(root):
        dirs[:] = sorted(set(dirs) - SKIP)
        files.extend(str((Path(directory) / n).relative_to(root)) for n in names)
    return sorted(p for p in files if not spec.match_file(p))


def cache_key(path, source):
    return hashlib.sha256((VERSION + "\0" + path + "\0" + source).encode()).hexdigest()


def index(root, persist=True):
    import json

    from ..models import Node
    from .incremental import fast_update, remember, revision

    root = Path(root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Choose a directory")
    start = time.perf_counter()
    graph = Graph(
        id=hashlib.sha256(str(root).encode()).hexdigest()[:16],
        name=root.name,
        version=VERSION,
    )
    chunks = {}
    pending = []
    paths = candidates(root)
    graph.skipped = tally(paths, ADAPTERS)
    with db() as conn:
        for path in paths:
            f = root / path
            if (
                suffix(path) not in ADAPTERS
                or f.is_symlink()
                or not f.resolve().is_relative_to(root)
                or not f.is_file()
                or f.stat().st_size > 1_000_000
            ):
                continue
            try:
                source = f.read_text(encoding="utf-8-sig")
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
        for path, c in sorted(chunks.items()):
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

        wildcards = {}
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
        for path, c in sorted(chunks.items()):
            local = {n["qualname"]: graph.nodes[n["id"]] for n in c["nodes"]}
            for q, kind, target, line in c["refs"]:
                src = local[q]
                written = target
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
                if typ and typ[0] not in "~*=?" and (tail or kind.startswith("DATA_")):
                    target = ".".join(filter(None, [lookup(q, typ), tail]))
                resolved = follow(lookup(q, target))
                if resolved not in byq and target:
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
                        module(path) if path.endswith(".py") else "",
                        written,
                        java=path.endswith(".java"),
                    )
                    resolved = found or resolved
                optional = kind in ("MAYBE_CALLS", "PASSES")
                passed = kind == "PASSES"
                if optional:
                    kind = "CALLS"
                    if resolved not in byq or byq[resolved].kind not in (
                        "function",
                        "method",
                    ):
                        continue
                if kind == "DATA_SAVE":
                    model = inference.model(q, module(path), written)
                    resolved = next(
                        (c for c in inference.lineage(model or "") if tables.get(c)),
                        "",
                    )
                    kind = "DATA_WRITE"
                if kind.startswith("DATA_"):
                    if resolved not in tables:
                        if resolved.endswith("()"):
                            resolved = resolved[:-2]
                        if resolved not in tables:
                            continue
                    if not tables[resolved]:
                        continue
                    target = "table:" + tables[resolved]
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
                if passed:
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
                if not dst and kind == "CALLS" and src.lang == "py":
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
                if not dst:
                    dst = symbol(
                        "external_api",
                        "ext",
                        "",
                        resolved,
                        is_external=True,
                        layer="external",
                    )
                    res = "unresolved"
                dst = graph.nodes.setdefault(dst.id, dst)
                if kind == "CALLS" and dst.kind == "class":
                    kind = "INSTANTIATES"
                link(src, dst, kind, line, res)
        from ..adapters.cobol import field_references

        field_references(graph, edges, link)
        link_requests(graph, link)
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
        seen = (
            set(nx.multi_source_dijkstra_path_length(dag, entries, weight=None))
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

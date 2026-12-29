"""Taking code out of CodeAtlas itself, in memory, and looking who notices.

Who really uses it is found without CodeAtlas: Python's own parser lists every import.
"""

import ast
import random
from pathlib import Path

import pytest

import codeatlas
from codeatlas.analysis.detect import Desk
from codeatlas.analysis.drafts import Draft, analyse
from codeatlas.indexing.engine import index

ROOT = Path(codeatlas.__file__).parent


@pytest.fixture(scope="module")
def own(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("CODEATLAS_DATA", str(tmp_path_factory.mktemp("data")))
        yield index(ROOT, persist=False)


@pytest.fixture(autouse=True)
def data(monkeypatch, tmp_path):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))


def without(text, names):
    """The text without these definitions, as somebody deletes them."""
    rows, gone = text.splitlines(True), set()
    for n in ast.parse(text).body:
        if getattr(n, "name", "") in names:
            first = min([n.lineno, *(d.lineno for d in n.decorator_list)])
            gone |= set(range(first, n.end_lineno + 1))
    assert gone
    return "".join(row for i, row in enumerate(rows, 1) if i not in gone)


def importers(g):
    """Each import of a name from another file: who, from where, what, and if at once."""
    found = []
    for path, text in g.sources.items():
        if not path.endswith(".py") or path.startswith("samples/"):
            continue
        folder = path.split("/")[:-1]
        for n in ast.walk(ast.parse(text)):
            if not isinstance(n, ast.ImportFrom) or not n.level:
                continue
            base = "/".join(
                [
                    *folder[: len(folder) - n.level + 1],
                    *(n.module or "").split("."),
                ]
            ).strip("/")
            for a in n.names:
                for home in (base + ".py", base + "/__init__.py"):
                    if home in g.sources:
                        found.append((path, home, a.name, n.lineno, not n.col_offset))
    return found


SYNTAX = "analysis/syntax.py"
CASES = {
    # analysis/meaning.py has a function of the same name.
    "same name": {"indexing/aside.py": ["uses"]},
    "two functions": {SYNTAX: ["check", "stopped"]},
    "a class": {SYNTAX: ["Syntax"]},
    "several files": {
        "indexing/coverage.py": ["gap"],
        "analysis/versus.py": ["compare"],
    },
    "mixed": {
        SYNTAX: ["check", "stopped", "Syntax"],
        "indexing/coverage.py": ["gap"],
        "analysis/versus.py": ["compare"],
    },
}
LEAST = {
    "same name": {"analysis/drafts.py", "analysis/detect.py"},
    "two functions": {
        "analysis/drafts.py",
        "analysis/detect.py",
        "analysis/mending.py",
        "workbench.py",
    },
}


@pytest.mark.parametrize("case", CASES)
def test_everyone_who_imports_what_is_gone_is_named(own, case):
    gone = CASES[case]
    texts = {path: without(own.sources[path], names) for path, names in gone.items()}
    users = {
        (path, line)
        for path, home, name, line, _ in importers(own)
        if name in gone.get(home, ())
    }
    assert {path for path, _ in users} >= LEAST.get(case, set()) and users
    a = analyse(own, [Draft(path=p, text=t) for p, t in texts.items()])
    assert a.risk.level == "High"
    assert users <= {(b.path, b.line) for b in a.breaks}
    dead = {s.path for s in a.unloaded if not s.late}
    assert {path for path, _ in users} <= dead
    # The model is sent each of those lines too, and no word of what was found here.
    desk = Desk(own, texts)
    for path, line in users:
        assert any(p.path == path and p.first <= line <= p.last for p in desk.pieces)
    assert {g.partition(" ")[0] for g in desk.gone} == {
        n for v in gone.values() for n in v
    }


def test_no_deletion_goes_unnoticed(own):
    used = {}
    for path, home, name, _, _ in importers(own):
        used.setdefault((home, name), set()).add(path)
    defined = {
        (path, n.name)
        for path, text in own.sources.items()
        if path.endswith(".py")
        for n in ast.parse(text).body
        if isinstance(n, ast.FunctionDef | ast.ClassDef)
    }
    some = random.Random(1).sample(sorted(used.keys() & defined), 8)
    for path, name in some:
        text = without(own.sources[path], [name])
        a = analyse(own, [Draft(path=path, text=text)])
        assert used[path, name] <= {b.path for b in a.breaks}, (path, name)

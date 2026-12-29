"""What stops while Python loads a file, and which tests notice it for certain."""

import pytest

from codeatlas.analysis.certain import at_call, at_load, promised
from codeatlas.analysis.drafts import Draft, analyse
from codeatlas.indexing.engine import index

MODEL = """class Design:
    size = 1


def drawn(d: Design):
    return d


def other():
    return Design()
"""
USER = "from model import drawn\n\n\ndef used():\n    return drawn(1)\n"
TEST = "from user import used\n\n\ndef test_used():\n    assert used()\n"


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))

    def made(files):
        root = tmp_path / "project"
        for path, text in files.items():
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text(text)
        return index(root, persist=False)

    return made


def held(a):
    return {s.path: s.why for s in a.unloaded if not s.late}


def without(text, name):
    """The text without a definition, up to the next one."""
    first = text.index(name)
    rest = text.find("\n\n\n", first)
    return text[:first] + (text[rest + 3 :] if rest > 0 else "")


def test_a_file_that_uses_its_own_deleted_class_while_it_loads(project):
    g = project({"model.py": MODEL, "user.py": USER, "test_user.py": TEST})
    gone = without(MODEL, "class Design")
    a = analyse(g, [Draft(path="model.py", text=gone)])
    assert held(a) == {
        "model.py": "still uses Design, outside of its functions",
        "user.py": "needs model.py",
        "test_user.py": "needs user.py",
    }
    # It does not get weaker with each step, as a guess about a result does.
    found = {f.path: f for f in a.files}
    assert found["user.py"].estimate == found["test_user.py"].estimate == 100
    assert a.reach.certain == a.reach.downstream == 2
    assert a.tests[0].place.name == "test_used"
    assert a.tests[0].fails == "test_user.py cannot load: it needs user.py"
    assert "cannot load any more" in a.explanation.claims[1].text


def test_annotations_that_wait_stop_nothing(project):
    late = "from __future__ import annotations\n\n\n"
    g = project({"model.py": late + MODEL, "user.py": USER, "test_user.py": TEST})
    text = late + without(MODEL, "class Design")
    a = analyse(g, [Draft(path="model.py", text=text)])
    # It fails when other() runs, which is a break and stops no file.
    assert not a.unloaded and [b.asks for b in a.breaks] == ["Design"]


def test_what_runs_for_certain_when_a_file_is_loaded():
    found = at_load(
        "@plug.on\ndef f(a: Typed, b=first()) -> Given:\n    return inside\n"
        "class C(Base):\n    held: Field = made()\n    def m(self):\n        deep()\n"
        "if ready:\n    maybe()\ntry:\n    risky()\nexcept E:\n    pass\n"
        "rows = [cell(x) for x in table]\nlater = lambda: never\n"
    )
    assert {"plug", ".on", "Typed", "first", "Given", "Base", "Field"} <= found.keys()
    assert {"made", "ready", "table"} <= found.keys()
    assert not {"inside", "deep", "maybe", "risky", "cell", "never"} & found.keys()


def test_a_use_through_the_module_stops_only_where_it_runs_at_once(project):
    g = project(
        {
            "model.py": MODEL,
            "now.py": "import model\n\nPLAN = model.Design()\n",
            "then.py": "import model\n\n\ndef plan():\n    return model.Design()\n",
            "fits.py": "from model import other\n\nGOT = other()\n",
        }
    )
    a = analyse(g, [Draft(path="model.py", text="def drawn(d):\n    return d\n")])
    assert held(a) == {
        "now.py": "still uses Design, outside of its functions",
        "fits.py": "imports what is gone from model.py",
    }
    a = analyse(
        g, [Draft(path="model.py", text=MODEL.replace("def other()", "def other(n)"))]
    )
    assert held(a) == {
        "fits.py": "uses other in a way that does not fit, outside of its functions"
    }


PARTS = '__all__ = ["one", "two"]\n\n\ndef one():\n    return 1\n\n\n'
PARTS += "def two():\n    return 2\n\n\ndef _three():\n    return 3\n"
PACKAGE = {
    "pack/__init__.py": "from .inner import *\n",
    "pack/inner/__init__.py": "from .parts import *\nfrom .parts import _three\n",
    "pack/inner/parts.py": PARTS,
    "pack/apart.py": "def far():\n    return 1\n",
    "app.py": "import pack\n\n\ndef run():\n    return pack.two() + pack._three()\n",
    "test_app.py": "import app\n\n\ndef test_run():\n    assert app.run()\n",
}


def test_names_are_followed_through_packages_that_pass_on_everything(project):
    g = project(PACKAGE)
    called = {
        (g.nodes[e.dst].path, g.nodes[e.dst].name, e.resolution)
        for e in g.edges
        if e.kind == "CALLS" and g.nodes[e.src].name == "run"
    }
    assert ("pack/inner/parts.py", "two", "exact") in called
    # A name with an underscore does not come along with a star.
    assert not any(path and name == "_three" for path, name, _ in called)
    own = {**PACKAGE, "pack/__init__.py": "from .inner import *\n\n\ndef two(): ...\n"}
    g = project(own)
    (to,) = [
        g.nodes[e.dst]
        for e in g.edges
        if e.kind == "CALLS" and g.nodes[e.src].name == "run"
        if g.nodes[e.dst].name == "two"
    ]
    assert to.path == "pack/__init__.py"


def test_a_list_of_names_that_changes_is_read_again(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))
    root = tmp_path / "project"
    for path, text in PACKAGE.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text)

    def users(g):
        two = next(n.id for n in g.nodes.values() if n.name == "two" and n.path)
        kinds = ("CONTAINS", "IMPORTS")
        return {
            g.nodes[e.src].name for e in g.edges if e.dst == two and e.kind not in kinds
        }

    assert users(index(root)) == {"run"}
    # Nothing but the list differs, which the fast path has to notice.
    parts = PARTS.replace('["one", "two"]', '["one"]')
    (root / "pack/inner/parts.py").write_text(parts)
    assert users(index(root)) == set()


def test_a_name_that_only_all_still_lists_stops_the_whole_package(project):
    g = project(PACKAGE)
    gone = without(PARTS, "def two")
    assert promised(gone) == ["two"] and not promised(PARTS)
    a = analyse(g, [Draft(path="pack/inner/parts.py", text=gone)])
    stopped = held(a)
    assert stopped["pack/inner/__init__.py"] == (
        "imports all that parts.py lists in __all__, and two is gone"
    )
    assert stopped["app.py"] == "needs pack/__init__.py"
    # Python loads the package around a file before the file.
    assert stopped["pack/apart.py"] == (
        "is in a package, and pack/__init__.py cannot load"
    )
    # Taken out of the list as well, only the call is wrong.
    clean = gone.replace('["one", "two"]', '["one"]')
    a = analyse(g, [Draft(path="pack/inner/parts.py", text=clean)])
    assert not a.unloaded and [b.path for b in a.breaks] == ["app.py"]


def test_a_table_that_is_made_while_a_file_loads(project):
    """The deleted function is only named in one that runs at once."""
    g = project(
        {
            "kinds.py": "def plain(x):\n    return x\n",
            "table.py": "import kinds\n\n\ndef listed():\n    return [kinds.plain]\n",
            "app.py": "from table import listed\n\nTABLE = listed()\n",
            "lazy.py": "from table import listed\n\n\ndef get():\n"
            "    if not get:\n        return listed()\n",
        }
    )
    a = analyse(g, [Draft(path="kinds.py", text="")])
    assert held(a) == {"app.py": "calls listed, which still uses plain"}


def test_a_test_that_surely_runs_what_is_gone_goes_first(project):
    tests = "import shop\n\n\ndef test_a_rare_case():\n    if shop.OPEN:\n"
    tests += "        assert shop.price(1)\n\n\n"
    tests += "def test_the_price():\n    assert shop.price(1) == 2\n\n\n"
    tests += "def test_it_is_refused(monkeypatch):\n"
    tests += "    monkeypatch.setattr(shop, 'rate', lambda: 1)\n"
    tests += "    assert shop.price(1)\n"
    code = "OPEN = 0\n\n\ndef rate():\n    return 2\n\n\n"
    code += "def price(n):\n    return n * rate()\n"
    skipped = "import pytest\nimport shop\n\npytest.importorskip('nothing')\n\n\n"
    skipped += "def test_far():\n    assert shop.price(1)\n    assert shop.rate()\n"
    g = project({"shop.py": code, "test_shop.py": tests, "test_far.py": skipped})
    a = analyse(g, [Draft(path="shop.py", text=without(code, "def rate"))])
    assert [(t.place.name, t.fails) for t in a.tests if t.fails] == [
        ("test_the_price", "It calls price, which still uses rate")
    ]
    assert a.tests[0].place.name == "test_the_price" and len(a.tests) == 4


def test_what_a_function_runs_for_certain():
    text = "def f(x):\n    first()\n    if x:\n        return 1\n    after()\n"
    text += "def g():\n    yield late()\n"
    text += "@mark.skip\ndef h():\n    never()\n"
    text += "def t():\n    with raises(E):\n        fails()\n    n: Kind = made()\n"
    found = {name: {*used} for (name, _), used in at_call(text).items()}
    assert found == {"f": {"first", "x"}, "t": {"raises", "E", "made"}}


def test_what_a_file_lists_and_only_has_inside_a_function():
    text = '__all__ = ["total", "rate", "kept"]\n'
    text += "def report():\n    global kept\n    total = kept = 1\n    return total\n"
    assert promised(text) == ["total", "rate"]
    assert promised(text + "globals()['total'] = 1\n") == []


def test_a_line_that_names_two_things_alike(project):
    g = project(
        {
            "a.py": "def size(x):\n    return x\n",
            "b.py": "def size(x):\n    return x + 1\n",
            "both.py": "import a\nimport b\n\n\ndef same(x):\n"
            "    return a.size(x) == b.size(x)\n",
        }
    )
    a = analyse(g, [Draft(path="b.py", text="")])
    assert [(b.path, b.asks) for b in a.breaks] == [("both.py", "size")]


def test_a_test_that_only_loads_the_file_is_offered_as_a_guess(project):
    tools = "def far(x):\n    return x + 1\n\n\ndef near(x):\n    return x\n\n\n"
    tools += "TABLE = {'far': 1}\n\n\ndef call(name, x):\n"
    tools += "    return globals()[name](x)\n"
    tests = "import tools\n\n\ndef test_near():\n    assert tools.near(1)\n\n\n"
    tests += "def test_far_by_name():\n    assert tools.call('far', 1) == 2\n"
    g = project({"tools.py": tools, "test_tools.py": tests})
    a = analyse(g, [Draft(path="tools.py", text=tools.replace("x + 1", "x + 2"))])
    assert a.tests[0].place.name == "test_far_by_name"
    assert a.tests[0].guess.startswith("No way from this test to the edited code")
    assert not a.tests[0].fails and a.report.test_count == 0


def test_a_function_that_runs_at_once_and_loads_what_is_broken(project):
    g = project(
        {
            "low.py": "def gone():\n    return 1\n",
            "mid.py": "from low import gone\n",
            "start.py": "def go():\n    import mid\n\n    return mid\n",
            "app.py": "from start import go\n\ngo()\n",
        }
    )
    a = analyse(g, [Draft(path="low.py", text="")])
    # start.py loads: nobody runs its function while that happens.
    assert held(a) == {
        "mid.py": "imports what is gone from low.py",
        "app.py": "calls go, which imports mid.py, which cannot load",
    }


def test_a_file_that_only_passes_a_name_on_stops_its_users(project):
    g = project(
        {
            "pack/__init__.py": "",
            "pack/low.py": "def gone():\n    return 1\n",
            "pack/mid.py": "from .low import gone as gone\n",
            "app.py": "from pack.mid import gone\n",
        }
    )
    a = analyse(g, [Draft(path="pack/low.py", text="")])
    assert held(a).keys() == {"pack/mid.py", "app.py"}


def test_a_metaclass_is_needed_to_make_a_class(project):
    g = project(
        {
            "meta.py": "class Meta(type):\n    pass\n",
            "model.py": "import meta\n\n\nclass Model(metaclass=meta.Meta):\n    pass\n",
        }
    )
    a = analyse(g, [Draft(path="meta.py", text="")])
    assert "model.py" in held(a) and a.breaks

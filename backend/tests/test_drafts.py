"""What unsaved edits can do to the rest of a project, on the sample that comes with it."""

import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import codeatlas
from codeatlas import workbench
from codeatlas.analysis import wording
from codeatlas.analysis.drafts import (
    Draft,
    Outdated,
    Refused,
    Watched,
    analyse,
    baseline,
)
from codeatlas.api import app
from codeatlas.indexing.engine import index
from codeatlas.indexing.store import repos

SHOP = Path(codeatlas.__file__).parent / "samples" / "shop"
PRICING, CHECKOUT = "shop/pricing.py", "shop/checkout.py"
PAYMENTS = "shop/payments.py"
INVOICES, ORDERS = "shop/invoices.py", "shop/api/orders.py"
TEST = "tests/test_pricing.py"


@pytest.fixture(autouse=True)
def data(monkeypatch, tmp_path):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("CODEATLAS_ENABLE_WORKSPACE", "1")
    monkeypatch.delenv("CODEATLAS_MODEL", raising=False)


@pytest.fixture
def shop(data):
    return index(SHOP, persist=False)


def edited(g, *changes, watch=()):
    """An analysis of (path, old, new) replacements."""
    texts = {}
    for path, old, new in changes:
        text = texts.get(path, g.sources[path])
        assert old in text
        texts[path] = text.replace(old, new)
    return analyse(g, [Draft(path=p, text=t) for p, t in texts.items()], "", watch)


def small(tmp_path, files):
    root = tmp_path / "project"
    for path, text in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text)
    return index(root, persist=False)


def by_path(a):
    paths = [f.path for f in a.files]
    assert len(paths) == len(set(paths))
    return {f.path: f for f in a.files}


REGION = [
    (PRICING, "items, discount=0", "items, region, discount=0"),
    (PRICING, "1 + TAX_RATE", '1 + {"UK": 0.2}[region]'),
]
FIX = (CHECKOUT, 'cart["items"], cart["d', 'cart["items"], cart["region"], cart["d')


def test_a_logic_edit_reaches_the_order_api(shop):
    a = edited(
        shop,
        (PRICING, "(subtotal - discount) * (1 + TAX_RATE)", "subtotal - discount"),
    )
    files = by_path(a)
    assert {p: f.relation for p, f in files.items()} == {
        CHECKOUT: "direct",
        INVOICES: "direct",
        TEST: "direct",
        ORDERS: "indirect",
        "tests/test_checkout.py": "indirect",
    }
    assert not a.breaks and a.complete
    # Farther away is felt less, by the rule that the screen explains.
    assert files[CHECKOUT].estimate == 75
    assert files[ORDERS].estimate == round(75 * 0.7)
    order = next(w for w in a.workflows if w.entry.name == "POST /orders")
    assert [h.source.name for h in order.trace] == [
        "calculate_total",
        "place_order",
        "create_order",
    ]
    for hop in order.trace:
        assert hop.snippet in shop.sources[hop.path].splitlines()[hop.line - 1]
    # Two of the five are tests. The edited file is counted apart from them.
    r = a.reach
    assert (r.edited, r.downstream, r.tests, r.files) == (1, 5, 2, 6)
    assert r.percent == round(100 * 6 / r.total, 1)
    # How likely, times how far. Nothing else is in the score.
    odds, far = (int(x.says.rstrip("%")) for x in a.risk.answers[:2])
    assert [x.key for x in a.risk.answers] == ["chance", "spread", "harm"]
    assert a.risk.score == round(odds * far / 100)
    assert a.report.impact.answers == a.risk.answers
    assert a.report.impact.risk == a.risk.score
    # What has nothing to do with prices is nowhere to be seen.
    assert "newsletter" not in a.model_dump_json()


def test_removed_code_is_found_through_the_original(shop):
    text = shop.sources[PRICING]
    start, end = text.index("def calculate_total"), text.index("def format_price")
    a = analyse(shop, [Draft(path=PRICING, text=text[:start] + text[end:])])
    assert [(c.status, c.name) for c in a.changes] == [("removed", "calculate_total")]
    assert {f.path for f in a.files if f.relation == "broken"} == {
        CHECKOUT,
        INVOICES,
        TEST,
        # These need a file that needs what is gone, so they do not load either.
        "shop/api/orders.py",
        "tests/test_checkout.py",
    }
    broken = next(b for b in a.breaks if b.by == "place_order")
    assert (broken.path, broken.line) == (CHECKOUT, 11)
    assert "was removed" in broken.text and a.risk.level == "High"


def test_a_rename_breaks_callers_until_they_follow(shop):
    name = "calculate_total", "order_total"
    a = edited(shop, (PRICING, *name))
    assert [(c.status, c.was_name, c.name) for c in a.changes] == [("renamed", *name)]
    assert any("now called order_total" in b.text for b in a.breaks)
    # Every caller but one follows.
    part = edited(shop, *((p, *name) for p in (PRICING, CHECKOUT, TEST)))
    assert {b.path for b in part.breaks} == {INVOICES}
    whole = edited(shop, *((p, *name) for p in (PRICING, CHECKOUT, TEST, INVOICES)))
    assert not whole.breaks and not whole.files
    assert (whole.risk.score, whole.risk.level) == (0, "None")


def test_a_second_edit_repairs_what_the_first_broke(shop):
    first = edited(shop, *REGION)
    assert first.changes[0].aspects[0].kind == "signature"
    assert {b.path for b in first.breaks} == {CHECKOUT, INVOICES, TEST}
    # The checkout still passes two values, but the discount arrives as the region.
    assert by_path(first)[CHECKOUT].relation == "broken"
    landed = next(b.text for b in first.breaks if b.path == CHECKOUT)
    assert "handed over as discount and now arrives as region" in landed
    second = edited(
        shop, *REGION, FIX, (INVOICES, 'order["items"])', 'order["items"], "UK")')
    )
    assert {b.path for b in second.breaks} == {TEST}
    third = edited(
        shop,
        *REGION,
        FIX,
        (INVOICES, 'order["items"])', 'order["items"], "UK")'),
        (TEST, "}])", '}], "UK")'),
        (TEST, "}], 5)", '}], "UK", 5)'),
    )
    assert not third.breaks
    # What is broken for certain needs no estimate, however little is left of it.
    assert first.risk.score == second.risk.score == 100 > third.risk.score
    assert third.reach.edited == 4


# A rule in one file and its caller in another ---------------------------------

RULE = [
    (PAYMENTS, "check_payment(total)", "check_payment(total, limit)"),
    (PAYMENTS, "total > ONLINE_LIMIT", "total > limit"),
]
CALL = "payments.check_payment(total)"
REPAIR = (CHECKOUT, CALL, "payments.check_payment(total, payments.ONLINE_LIMIT)")


def seen(a):
    return [Watched(kind=b.kind, caller=b.caller, target=b.target) for b in a.breaks]


def test_before_any_edit_the_call_fits(shop):
    (call,) = baseline(shop, PAYMENTS).calls
    assert (call.caller.name, call.target.name) == ("place_order", "check_payment")
    assert (call.call.path, call.call.line, call.verdict) == (CHECKOUT, 12, "fits")
    assert not analyse(shop, []).breaks
    with pytest.raises(Refused):
        baseline(shop, "nowhere.py")


def test_a_mismatch_shows_both_sides_and_the_way_in(shop):
    a = edited(shop, *RULE)
    (b,) = a.breaks
    assert a.complete and "does not pass limit" in b.text
    # The call is in a file without an edit, the definition in a draft.
    assert (b.path, b.line, b.version, b.snippet) == (CHECKOUT, 12, "original", CALL)
    assert (b.was.version, b.was.text) == ("original", "def check_payment(total):")
    assert (b.now.version, b.now.text) == ("draft", "def check_payment(total, limit):")
    assert [(h.target.name, h.path, h.line) for h in b.trace] == [
        ("place_order", CHECKOUT, 12),
        ("create_order", ORDERS, 14),
        ("POST /orders", ORDERS, 12),
    ]
    run = next(t for t in a.tests if t.place.name == "test_a_large_order_is_refused")
    assert [h.target.name for h in run.trace] == ["place_order", run.place.name]
    # Edited files are counted apart, and what has no part in this is not listed.
    assert (a.reach.edited, a.reach.downstream) == (1, 3)
    listed = {f.path for f in [*a.files, *a.importers]}
    assert listed == {CHECKOUT, ORDERS, "tests/test_checkout.py"}


def test_the_repair_in_the_other_file_resolves_that_finding(shop):
    first = edited(shop, *RULE)
    for watch in (seen(first), []):  # also when the page was loaded again
        a = edited(shop, *RULE, REPAIR, watch=watch)
        assert a.complete and not a.breaks and not a.unsettled
        (r,) = a.resolved
        assert r.id == first.breaks[0].id and r.text == "It now passes limit"
        assert (r.was.version, r.was.line, r.was.text) == ("original", 12, CALL)
        assert (r.now.version, r.now.line, r.now.text) == ("draft", 12, REPAIR[2])
        # The rule itself works differently, so the way to the API stays listed.
        assert "test it" in r.still and r.trace[-1].target.name == "POST /orders"
        assert [w.entry.name for w in a.workflows] == ["POST /orders"]
    assert a.risk.score < first.risk.score


def test_a_line_that_moves_resolves_nothing(shop):
    first = edited(shop, *RULE)
    note = (CHECKOUT, '"""Turns', '# A note\n\n"""Turns')
    a = edited(shop, *RULE, note, watch=seen(first))
    assert [(b.id, b.line) for b in a.breaks] == [(first.breaks[0].id, 14)]
    assert not a.resolved


@pytest.mark.parametrize(
    "path, old, new",
    [
        (CHECKOUT, "payments.ONLINE_LIMIT)", "payments.ONLINE_LIMIT"),
        (PAYMENTS, "limit):", "limit:"),
    ],
)
def test_a_syntax_error_leaves_the_finding_undecided(shop, path, old, new):
    watch = seen(edited(shop, *RULE))
    a = edited(shop, *RULE, REPAIR, (path, old, new), watch=watch)
    assert not a.complete and not a.resolved and not a.breaks
    (u,) = a.unsettled
    assert u.id == edited(shop, *RULE).breaks[0].id and u.path == path
    assert a.risk.level == "High"


@pytest.mark.parametrize(
    "call",
    [
        "payments.check_payment(*[total, 1])",  # as many as the list holds
        "getattr(payments, 'x').check_payment(total, 1)",  # nobody knows whose
    ],
)
def test_a_call_that_cannot_be_checked_is_not_a_repair(shop, call):
    a = edited(shop, *RULE, (CHECKOUT, CALL, call), watch=seen(edited(shop, *RULE)))
    assert not a.complete and not a.resolved and not a.breaks
    assert [u.line for u in a.unsettled] == [12]


@pytest.mark.parametrize(
    "edits, text",
    [
        ([(PAYMENTS, "(total)", "(total, limit=5000)")], "takes what this call"),
        ([*RULE, (CHECKOUT, f"    {CALL}\n", "")], "no longer calls"),
    ],
)
def test_other_ways_to_settle_it(shop, edits, text):
    a = edited(shop, *edits, watch=seen(edited(shop, *RULE)))
    assert not a.breaks and [text in r.text for r in a.resolved] == [True]


def test_code_that_is_gone_is_shown_in_the_original(shop):
    text = shop.sources[PAYMENTS]
    gone = text[: text.index("def check_payment")]
    a = analyse(shop, [Draft(path=PAYMENTS, text=gone)])
    (b,) = a.breaks
    assert b.kind == "gone" and b.now is None
    assert (b.was.version, b.was.line) == ("original", 6)
    source = b.trace[0].source
    assert (source.version, source.line) == ("original", 6)
    assert a.changes[0].version == "original"


def test_a_value_that_is_passed_twice(shop):
    a = edited(shop, (CHECKOUT, "check_payment(total)", "check_payment(1, total=2)"))
    assert "passes total twice" in a.breaks[0].text


@pytest.mark.parametrize(
    "takes, call, broken",
    [
        ("b, a", "f(1, 2)", True),  # the same values in another order
        ("b, a", "f(a=1, b=2)", False),  # handed over by name
        ("first, b", "f(1, 2)", False),  # only another name
        ("a, b, c=0", "f(1, 2)", False),  # one more that can be left out
        ("a, c=0, b=0", "f(1, 2)", True),  # the same, but put in between
        ("b, a", "f(*pair)", False),  # nobody can tell
    ],
)
def test_values_that_land_in_another_place(tmp_path, takes, call, broken):
    (tmp_path / "a.py").write_text("def f(a, b):\n    return a - b\n")
    (tmp_path / "b.py").write_text(
        f"from a import f\n\n\ndef g(pair):\n    return {call}\n"
    )
    g = index(tmp_path, persist=False)
    text = f"def f({takes}):\n    return 1 - b\n"
    a = analyse(g, [Draft(path="a.py", text=text)])
    assert bool(a.breaks) == broken


def test_values_that_land_in_another_place_in_typescript(tmp_path):
    (tmp_path / "a.ts").write_text(
        "export function f(a: number, b: number) {\n  return a - b;\n}\n"
    )
    (tmp_path / "b.ts").write_text(
        'import { f } from "./a";\nexport function g() {\n  return f(1, 2);\n}\n'
    )
    g = index(tmp_path, persist=False)
    text = g.sources["a.ts"].replace("a: number, b: number", "b: number, a: number")
    a = analyse(g, [Draft(path="a.ts", text=text)])
    assert [b.by for b in a.breaks] == ["g"]


def test_comments_and_layout_have_no_effect(shop):
    a = edited(
        shop,
        (PRICING, '"""The price of a cart, with tax."""', "# Other words\n"),
        (PRICING, "TAX_RATE = 0.2", "\nTAX_RATE = (0.2)  # one fifth\n"),
        (CHECKOUT, "    total = ", "\n    total = "),
    )
    assert not a.changes and not a.files and not a.importers and not a.unknowns
    assert (a.risk.score, a.risk.level, a.reach.files) == (0, "None", 0)
    assert all(e.quiet for e in a.edits)
    assert not a.report.tests


def test_another_name_for_a_local_variable_changes_nothing(tmp_path):
    text = "def total(items, tax):\n    net = sum(items)\n    return net + net * tax\n"
    g = small(
        tmp_path, {"a.py": text, "b.py": "from a import total\n\ntotal([1], 2)\n"}
    )
    renamed = analyse(g, [Draft(path="a.py", text=text.replace("net", "before_tax"))])
    assert (renamed.risk.score, renamed.risk.level) == (0, "None")
    # Callers can use the name of a parameter, and swapped names give another result.
    for old, new in (("tax", "rate"), ("net + net * tax", "tax + tax * net")):
        a = analyse(g, [Draft(path="a.py", text=text.replace(old, new))])
        assert a.risk.score > 0, new


def test_an_edit_to_a_write_is_told_from_one_to_a_text(tmp_path):
    text = (
        "def save(db, order):\n    db.execute('INSERT INTO orders VALUES (?)', order)\n"
        "\n\ndef hello(name):\n    return 'Hello ' + name\n"
    )
    g = small(tmp_path, {"a.py": text})
    write = analyse(
        g, [Draft(path="a.py", text=text.replace("INSERT INTO", "DELETE FROM"))]
    )
    words = analyse(g, [Draft(path="a.py", text=text.replace("Hello", "Dear"))])
    assert write.risk.score == words.risk.score
    assert (write.risk.level, words.risk.level) == ("Medium", "Low")
    assert "That harm stays" in write.risk.says


def test_the_answer_of_the_ai_changes_how_likely_it_is(shop):
    from codeatlas.analysis.drafts import after_answer

    a = edited(shop, (PRICING, "(1 + TAX_RATE)", "(2 + TAX_RATE)"))
    finds = SimpleNamespace(
        status="findings", findings=[SimpleNamespace(doubts=[])], syntax=None
    )
    calm = SimpleNamespace(status="none", findings=[])
    more, less = after_answer(a, finds), after_answer(a, calm)
    assert less.score < a.risk.score < more.score
    assert less.level == "Low"
    # How far it goes and what it harms has nothing to do with the AI.
    assert more.answers[1:] == less.answers[1:] == a.risk.answers[1:]
    # What did not hold up, or no answer, tells nothing new.
    finds.findings[0].doubts = ["No such line"]
    assert after_answer(a, finds) is None
    assert after_answer(a, SimpleNamespace(status="unclear", findings=[])) is None
    # No answer of a model outweighs what is known to be broken.
    broken = edited(shop, *REGION)
    assert broken.risk.score == 100 and after_answer(broken, calm) is None


def test_a_comment_between_a_decorator_and_its_function(tmp_path):
    text = "class A:\n    @classmethod\n    def f(cls):\n        return 1\n"
    (tmp_path / "a.py").write_text(text)
    g = index(tmp_path, persist=False)
    noted = text.replace("    def", "# valid, though oddly placed\n    def")
    a = analyse(g, [Draft(path="a.py", text=noted)])
    assert a.complete and (a.risk.score, a.risk.level) == (0, "None")


def test_an_edit_that_cannot_be_read_is_never_harmless(shop):
    a = edited(shop, (PRICING, "calculate_total(items", "calculate_total((items"))
    assert not a.complete and a.risk.level == "High"
    assert a.edits[0].problem and a.edits[0].problem_line == 6
    assert a.unknowns[0].kind == "syntax"
    # Who depended on that code is still told, but not as something this edit does.
    assert not a.files and not a.breaks
    assert CHECKOUT in {f.path for f in a.last_readable.files}


def test_shared_constants_and_dropped_imports(shop):
    a = edited(shop, (PRICING, "0.2", "0.25"))
    assert a.changes[0].kind == "value"
    assert a.files[0].trace[0].source.name == "TAX_RATE"
    b = edited(shop, (CHECKOUT, "from shop.pricing import calculate_total\n", ""))
    assert [(x.path, x.by) for x in b.breaks] == [(CHECKOUT, "place_order")]
    assert "no longer imported" in b.breaks[0].text


def test_apis_and_stored_data(shop):
    a = edited(shop, (ORDERS, '"/orders")', '"/v2/orders")'))
    assert [c.aspects[0].kind for c in a.changes] == ["api"]
    assert a.workflows[0].changed and a.unknowns[0].kind == "outside"
    b = edited(shop, ("shop/storage.py", "INTO ORDERS", "INTO ARCHIVE"))
    assert "Now writes ARCHIVE" in {x.text for x in b.changes[0].aspects}
    # What reads the table that is no longer written feels it too.
    reading = next(w for w in b.workflows if w.entry.name.startswith("GET /orders"))
    assert [h.target.name for h in reading.trace][:2] == ["ORDERS", "find_order"]


def test_files_that_use_each_other_are_listed_once(shop):
    a = edited(
        shop, ("shop/catalogue.py", "return sorted(PRODUCTS)", "return PRODUCTS")
    )
    assert set(by_path(a)) == {"shop/search.py", "shop/catalogue.py"}
    for f in a.files:
        names = [f.trace[0].source.id, *(h.target.id for h in f.trace)]
        assert len(names) == len(set(names))


def test_a_file_that_only_imports_is_kept_apart(tmp_path):
    g = small(
        tmp_path,
        {
            "tools.py": "def one():\n    return 1\n\n\ndef two():\n    return 2\n",
            "user.py": "import tools\n\n\ndef use():\n    return tools.two()\n",
        },
    )
    a = edited(g, ("tools.py", "return 1", "return 11"))
    assert not a.files and [f.path for f in a.importers] == ["user.py"]
    assert a.reach.downstream == 0 and a.reach.importers == 1


def test_a_method_that_an_inherited_one_replaces(tmp_path):
    g = small(
        tmp_path,
        {
            "a.py": "class Base:\n    def go(self):\n        return 1\n\n\n"
            "class Own(Base):\n    def go(self):\n        return 2\n\n"
            "    def stop(self):\n        return 3\n",
            "b.py": "from a import Own\n\n\ndef run():\n    return Own().go()\n",
        },
    )
    a = edited(g, ("a.py", "    def go(self):\n        return 2\n\n", ""))
    assert not a.breaks
    assert by_path(a)["b.py"].factors[0].percent == 60


TS = {
    "src/Price.tsx": "export default function Price(p: { n: number }) {\n"
    "  return <b>{p.n}</b>;\n}\n",
    "src/total.ts": "export function total(a: number, b = 0) {\n  return a + b;\n}\n",
    "src/Cart.tsx": "import Price from './Price';\nimport { total } from './total';\n\n"
    "export function Cart() {\n  return <Price n={total(1)} />;\n}\n",
}


def test_typescript(tmp_path):
    g = small(tmp_path, TS)
    quiet = edited(g, ("src/total.ts", "  return", "  // plainly\n  return"))
    assert not quiet.changes and quiet.risk.score == 0
    a = edited(g, ("src/total.ts", "a: number, b = 0", "a: number, b: number"))
    assert ["does not pass b" in b.text for b in a.breaks] == [True]
    gone = analyse(g, [Draft(path="src/Price.tsx", text="export const x = 1;\n")])
    assert {b.path for b in gone.breaks} == {"src/Cart.tsx"}
    bad = edited(g, ("src/total.ts", "a + b;", "a + ;"))
    assert not bad.complete and bad.risk.level == "High"


def test_java_and_a_language_without_a_syntax_check(tmp_path):
    g = small(
        tmp_path,
        {
            "Rate.java": "class Rate {\n  static int of(int a) {\n    return a;\n  }\n}\n",
            "Bill.java": "class Bill {\n  int sum() {\n    return Rate.of(1);\n  }\n}\n",
            "PAY.cbl": "       IDENTIFICATION DIVISION.\n       PROGRAM-ID. PAY.\n"
            "       PROCEDURE DIVISION.\n       MAIN-PARA.\n"
            "           PERFORM ADD-PARA.\n           STOP RUN.\n"
            "       ADD-PARA.\n           ADD 1 TO X.\n",
        },
    )
    assert not edited(g, ("Rate.java", "return", "/* so */ return")).changes
    a = edited(g, ("Rate.java", "return a", "return a + 1"))
    assert [f.path for f in a.files] == ["Bill.java"]
    b = edited(g, ("PAY.cbl", "ADD 1 TO X", "ADD 2 TO X"))
    assert b.changes and not b.complete
    assert "not checked in this language" in b.unknowns[0].text
    note = edited(g, ("PAY.cbl", "       ADD-PARA.", "      * NOTE\n       ADD-PARA."))
    assert not note.changes and note.risk.score == 0


def test_a_paragraph_with_a_new_name_is_missed_by_who_performs_it(tmp_path):
    g = small(
        tmp_path,
        {
            "PAY.cbl": "       IDENTIFICATION DIVISION.\n       PROGRAM-ID. PAY.\n"
            "       PROCEDURE DIVISION.\n           PERFORM ADD-PARA.\n"
            "           STOP RUN.\n       ADD-PARA.\n           ADD 1 TO X.\n"
        },
    )
    # The program holds the paragraph under its new name, and still asks for the old one.
    a = edited(g, ("PAY.cbl", "       ADD-PARA.\n", "       SUM-PARA.\n"))
    assert [(b.line, b.text) for b in a.breaks] == [
        (4, "It still uses ADD-PARA, which is now called SUM-PARA")
    ]
    assert a.risk.score == 100
    both = edited(
        g,
        ("PAY.cbl", "       ADD-PARA.\n", "       SUM-PARA.\n"),
        ("PAY.cbl", "PERFORM ADD-PARA", "PERFORM SUM-PARA"),
    )
    assert not both.breaks


def test_code_that_runs_when_a_file_is_loaded(shop):
    text = shop.sources[PRICING] + "\nprint(calculate_total([]))\n"
    a = analyse(shop, [Draft(path=PRICING, text=text)])
    assert a.changes[0].aspects[0].kind == "statement"
    # Whoever imports the file runs it too.
    assert {f.path for f in a.files} >= {CHECKOUT, INVOICES, TEST}
    assert a.files[0].trace[0].kind == "IMPORTS" and a.risk.score


def test_text_that_is_odd_but_the_same(shop):
    text = shop.sources[PRICING]
    for other in (text.replace("\n", "\r\n"), text.replace("\n", "\r")):
        assert not analyse(shop, [Draft(path=PRICING, text=other)]).edits
    with pytest.raises(Refused, match="not text"):
        analyse(shop, [Draft(path=PRICING, text=text + "#" + chr(0xD800))])
    deep = analyse(shop, [Draft(path=PRICING, text="x = " + "(" * 9000)])
    assert not deep.complete and deep.risk.level == "High"


def test_drafts_that_cannot_be_used(shop):
    with pytest.raises(Refused, match="not one of the files"):
        analyse(shop, [Draft(path="README.md", text="x")])
    text = shop.sources[PRICING]
    was = hashlib.sha256(text.encode()).hexdigest()
    assert not analyse(shop, [Draft(path=PRICING, text=text, base=was)]).changes
    with pytest.raises(Outdated):
        analyse(shop, [Draft(path=PRICING, text=text, base="0" * 64)])


# Over the network ------------------------------------------------------------


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def added(client):
    job = client.post("/repos/sample").json()
    for _ in range(200):
        job = client.get("/jobs/" + job["id"]).json()
        if job["state"] in ("done", "failed"):
            break
        time.sleep(0.02)
    assert job["state"] == "done"
    return job["repo"]


def body(client, repo, path, old, new, **more):
    text = client.get("/source", params={"repo": repo, "path": path}).json()["text"]
    assert old in text
    return {
        "repo": repo,
        "files": [{"path": path, "text": text.replace(old, new)}],
        **more,
    }


def test_samples_are_added_once_and_then_opened(client):
    def repo(name):
        return {s["id"]: s["repo"] for s in client.get("/samples").json()}[name]

    assert repo("sample-payroll") == ""
    job = client.post("/repos/sample", params={"name": "sample-payroll"}).json()
    while job["state"] not in ("done", "failed"):
        time.sleep(0.02)
        job = client.get("/jobs/" + job["id"]).json()
    assert job["state"] == "done"
    assert repo("sample-payroll") == job["repo"]
    assert client.post("/repos/sample?name=nothing").status_code == 404


def test_the_sample_is_a_copy_of_its_own(client):
    repo = added(client)
    assert added(client) == repo
    assert [r["name"] for r in client.get("/repos").json()] == ["sample-shop"]
    assert index(SHOP, persist=False).id != repo


def test_a_copy_from_an_earlier_release_is_replaced(client):
    repo = added(client)

    def opened():
        listed = client.get("/samples").json()
        return next(s["repo"] for s in listed if s["id"] == "sample-shop")

    assert opened() == repo
    home = workbench.shop_home()
    # Somebody's own edits are no reason to replace it.
    (home / "sample-shop" / "note.py").write_text("NOTE = 1\n")
    assert opened() == repo
    (home / "version").write_text("another")
    assert opened() == ""
    assert added(client) == repo and opened() == repo
    assert (home / "earlier-1" / "note.py").exists()
    assert not (home / "sample-shop" / "note.py").exists()


def test_an_answer_says_which_edit_it_is_about(client):
    repo = added(client)
    asked = body(client, repo, *RULE[0], revision=7)
    first = client.post("/drafts/analyze", json=asked).json()
    again = client.post("/drafts/analyze", json={**asked, "revision": 9}).json()
    assert (first["revision"], again["revision"]) == (7, 9)
    where = {"repo": repo, "path": PAYMENTS}
    assert client.get("/drafts/baseline", params=where).json()["count"] == 1
    where["path"] = "../x.py"
    assert client.get("/drafts/baseline", params=where).status_code == 400


def test_nothing_is_stored_by_an_analysis(client):
    repo = added(client)
    before = client.get(f"/repos/{repo}/graph").json()
    found = client.post(
        "/drafts/analyze", json=body(client, repo, PRICING, "0.2", "0.3", page="a")
    )
    assert found.status_code == 200 and found.json()["changes"]
    assert client.get(f"/repos/{repo}/graph").json() == before
    unknown = {"repo": repo, "files": [{"path": "../x.py", "text": ""}]}
    assert client.post("/drafts/analyze", json=unknown).status_code == 400
    assert (
        client.post("/drafts/analyze", json={**unknown, "repo": "x"}).status_code == 404
    )
    other = {"origin": "https://elsewhere.example"}
    assert (
        client.post("/drafts/analyze", json=unknown, headers=other).status_code == 403
    )


def test_a_patch_that_git_applies(client, tmp_path):
    repo = added(client)
    asked = body(client, repo, PRICING, 'f"£{amount:.2f}"\n', 'f"{amount} £"')
    asked["files"] += body(client, repo, PAYMENTS, "5000", "9000")["files"]
    text = client.post("/drafts/patch", json=asked).text
    assert "\\ No newline at end of file" in text
    subprocess.run(["cp", "-R", str(SHOP), str(tmp_path / "copy")], check=True)
    subprocess.run(
        ["git", "apply", "-"], input=text, text=True, cwd=tmp_path / "copy", check=True
    )
    for f in asked["files"]:
        assert (tmp_path / "copy" / f["path"]).read_text() == f["text"]


def test_a_saved_version_leaves_the_original_alone(client):
    repo = added(client)
    asked = body(client, repo, PRICING, "0.2", "0.3")
    new = client.post("/drafts/save", json=asked).json()
    assert new["name"] == "sample-shop-v2"

    def rate(key):
        where = {"repo": key, "path": PRICING}
        return client.get("/source", params=where).json()["text"].split("\n")[2]

    assert (rate(repo), rate(new["id"])) == ("TAX_RATE = 0.2", "TAX_RATE = 0.3")
    listed = client.get(f"/repos/{new['id']}/versions").json()
    assert [(v["name"], bool(v["version_of"])) for v in listed] == [
        ("sample-shop", False),
        ("sample-shop-v2", True),
    ]
    assert "+TAX_RATE = 0.3" in client.get(f"/repos/{new['id']}/patch").text
    # A version of a version belongs with the same original.
    next_ = client.post(
        "/drafts/save", json=body(client, new["id"], PRICING, "0.3", "0.4")
    ).json()
    assert next_["name"] == "sample-shop-v3"
    assert len(client.get(f"/repos/{repo}/versions").json()) == 3
    # Its tests and other files came along.
    assert len(client.get(f"/repos/{next_['id']}/graph").json()["nodes"]) == len(
        client.get(f"/repos/{repo}/graph").json()["nodes"]
    )
    assert client.delete("/repos/" + new["id"]).status_code == 204
    assert {r["id"] for r in repos()} == {repo, next_["id"]}


def test_what_is_not_saved(client):
    repo = added(client)
    broken = body(client, repo, PRICING, "def format_price(", "def format_price((")
    reply = client.post("/drafts/save", json=broken)
    assert reply.status_code == 400 and "pricing.py, line 12" in reply.json()["detail"]
    same = body(client, repo, PRICING, "0.2", "0.2")
    assert client.post("/drafts/save", json=same).status_code == 400
    stale = body(client, repo, PRICING, "0.2", "0.3")
    stale["files"][0]["base"] = "0" * 64
    assert client.post("/drafts/save", json=stale).status_code == 409
    assert len(client.get("/repos").json()) == 1


def test_a_newer_request_replaces_one_that_waits(client, monkeypatch):
    from threading import Event, Thread

    repo = added(client)
    begun, go = Event(), Event()
    real, ran = workbench.examined, []

    def slow(g, asked):
        ran.append(asked.files[0].text)
        begun.set()
        go.wait(5)
        return real(g, asked)

    monkeypatch.setattr(workbench, "examined", slow)
    replies = {}

    def send(rate):
        asked = body(client, repo, PRICING, "0.2", rate, page="p")
        replies[rate] = client.post("/drafts/analyze", json=asked).status_code

    threads = []
    for n, rate in enumerate(("0.3", "0.4", "0.5"), 1):
        threads.append(Thread(target=send, args=(rate,)))
        threads[-1].start()
        begun.wait(5)
        for _ in range(500):
            if workbench.turns.get((None, "p"), 0) >= n:
                break
            time.sleep(0.01)
    go.set()
    for t in threads:
        t.join()
    assert replies == {"0.3": 200, "0.4": 409, "0.5": 200} and len(ran) == 2


# In a model's words ----------------------------------------------------------


def answering(monkeypatch, sentences):
    """A stand-in for the language model. Returns what it was sent."""
    sent = []

    def completion(**asked):
        sent.append(asked)
        message = SimpleNamespace(content=json.dumps(sentences))
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    library = ModuleType("litellm")
    library.completion = completion
    monkeypatch.setitem(sys.modules, "litellm", library)
    monkeypatch.setenv("CODEATLAS_MODEL", "some/model")
    return sent


def test_nothing_is_sent_without_consent(client, monkeypatch):
    repo = added(client)
    asked = body(client, repo, PRICING, "0.2", "0.3")
    offline = client.post("/drafts/explain", json=asked).json()
    assert offline["mode"] == "offline" and "No AI model" in offline["note"]
    sent = answering(monkeypatch, [{"text": "TAX_RATE changed.", "cites": [1]}])
    assert client.get("/drafts/assistant").json() == {"model": "some/model"}
    refused = client.post("/drafts/explain", json=asked).json()
    assert refused["mode"] == "offline" and sent == []
    other = asked | {"consent": True, "to": "another/model"}
    refused = client.post("/drafts/explain", json=other)
    assert refused.status_code == 409 and "some/model" in refused.json()["detail"]
    assert sent == []
    agreed = client.post(
        "/drafts/explain", json=asked | {"consent": True, "to": "some/model"}
    ).json()
    assert agreed["mode"] == "model" and agreed["claims"][0]["places"][0]["line"] == 3
    # Only lines that are part of the findings were sent, not whole files.
    assert (
        len(sent) == 1
        and "TAX_RATE = 0.3" in str(sent)
        and "find_order" not in str(sent)
    )


def test_a_model_is_held_to_the_evidence(client, monkeypatch):
    repo = added(client)
    asked = body(client, repo, PRICING, "0.2", "0.3")
    asked |= {"consent": True, "to": "some/model"}
    good = {"text": "`TAX_RATE` has another value.", "cites": [1]}
    bad = [
        {"text": "It is 90% likely to fail.", "cites": [1]},
        {"text": "It breaks send_newsletter.", "cites": [1]},
        {"text": "All is well.", "cites": []},
        {"text": "All is well.", "cites": [99]},
        "All is well.",
    ]
    answering(monkeypatch, [good, *bad])
    found = client.post("/drafts/explain", json=asked).json()
    assert [c["text"] for c in found["claims"]] == [good["text"]]
    assert "5 that did not hold up were left out" in found["note"]
    answering(monkeypatch, bad)
    assert client.post("/drafts/explain", json=asked).json()["mode"] == "offline"
    monkeypatch.setitem(sys.modules, "litellm", None)
    gone = client.post("/drafts/explain", json=asked).json()
    assert gone["mode"] == "offline" and "did not answer" in gone["note"]
    assert wording.checked("no list", [])[0] == []


def test_a_file_that_imports_what_is_gone_does_not_load(tmp_path):
    g = small(
        tmp_path,
        {
            "words.py": "def far(a):\n    return a\n\n\ndef near(a):\n    return a\n",
            "filters.py": "from words import far\n\n\ndef check(a):\n    return far(a)\n",
            "server.py": "from flask import Flask\nfrom filters import check\n\n"
            "app = Flask(__name__)\n\n\n@app.get('/check')\ndef checked():\n"
            "    return check('a')\n\n\n@app.get('/health')\ndef health():\n"
            "    return 'ok'\n",
            "late.py": "def later():\n    from words import far\n\n    return far(1)\n",
            "other.py": "from words import near\n\n\ndef use():\n    return near(1)\n",
        },
    )
    a = edited(g, ("words.py", "def far(a):\n    return a\n\n\n", ""))
    assert [(s.path, s.loads, s.line, s.steps) for s in a.unloaded] == [
        ("filters.py", "words.py", 1, 1),
        ("server.py", "filters.py", 2, 2),
    ]
    # Also the route that has nothing to do with the edit, since its file does not load.
    flows = {w.entry.name: (w.estimate, w.broken, w.unloaded) for w in a.workflows}
    assert flows["GET /health"] == flows["GET /check"] == (100, True, "server.py")
    said = " ".join(c.text for c in a.explanation.claims)
    assert "filters.py and server.py cannot load any more" in said
    # Another name in its place, and everything loads again.
    fixed = edited(
        g,
        ("words.py", "def far(a):", "def wide(a):"),
        ("filters.py", "far", "wide"),
        ("late.py", "far", "wide"),
    )
    assert not fixed.unloaded and not fixed.breaks


def test_a_function_used_without_a_call_is_missed_when_it_is_gone(tmp_path):
    files = {
        "java.py": "def parse(text):\n    return text\n\n\ndef other():\n    return 2\n",
        "store.py": "class Newer(Exception):\n    pass\n\n\nLIMIT = 3\n",
        "registry.py": "import java\nimport store\n\nPARSERS = {'.java': java.parse}\n"
        "\n\ndef save():\n    try:\n        return PARSERS\n"
        "    except store.Newer:\n        return None\n",
    }
    g = small(tmp_path, files)
    a = edited(g, ("java.py", "def parse(text):\n    return text\n\n\n", ""))
    assert [(b.path, b.line, b.asks) for b in a.breaks] == [("registry.py", 4, "parse")]
    assert a.risk.level == "High"
    a = edited(g, ("store.py", "class Newer(Exception):\n    pass\n\n\n", ""))
    assert [(b.path, b.line) for b in a.breaks] == [("registry.py", 10)]


def test_a_file_is_followed_through_a_value_that_it_only_makes(tmp_path):
    # app.py cannot load, and neither can what imports `app`, which is no function.
    files = {
        "gaps.py": "def gap():\n    return 1\n\n\ndef rest():\n    return 2\n",
        "app.py": "from gaps import gap\n\napp = dict(gap=gap)\n",
        "report.py": "from gaps import gap\n\n\ndef build():\n    return gap()\n",
        # It reaches report.py within a function, and app.py at the top.
        "main.py": "from app import app\n\n\ndef run():\n    from report import build\n"
        "    return build(), app\n",
        "later.py": "def run():\n    from report import build\n    return build()\n",
    }
    g = small(tmp_path, files)
    a = edited(g, ("gaps.py", "def gap():\n    return 1\n\n\n", ""))
    assert [(s.path, s.loads, s.line, s.late) for s in a.unloaded] == [
        ("app.py", "gaps.py", 1, False),
        ("report.py", "gaps.py", 1, False),
        ("main.py", "app.py", 1, False),
        ("later.py", "report.py", 2, True),
    ]


def test_a_file_and_what_it_holds_may_have_the_same_name(tmp_path):
    files = {
        "gaps.py": "def gaps():\n    return 1\n\n\ndef rest():\n    return 2\n",
        "app.py": "from gaps import gaps\n\napp = dict(gaps=gaps)\n",
        "main.py": "from app import app\n\nprint(app)\n",
    }
    a = edited(
        small(tmp_path, files), ("gaps.py", "def gaps():\n    return 1\n\n\n", "")
    )
    assert ("app.py", 1) in [(b.path, b.line) for b in a.breaks]
    assert [(s.path, s.loads) for s in a.unloaded] == [
        ("app.py", "gaps.py"),
        ("main.py", "app.py"),
    ]


def test_a_project_that_is_itself_a_package(tmp_path):
    files = {
        "__init__.py": "from .core import Command\n",
        "core.py": "class Command:\n    pass\n\n\nclass Group:\n    pass\n",
    }
    a = edited(
        small(tmp_path, files), ("core.py", "class Command:\n    pass\n\n\n", "")
    )
    assert [(b.path, b.line) for b in a.breaks] == [("__init__.py", 1)]
    assert [s.path for s in a.unloaded] == ["__init__.py"]


def test_another_thing_of_the_same_name_does_not_hide_what_is_gone(tmp_path):
    server = (
        "from feed import refresh\nfrom rates import Rates\n\nrates = Rates()\n"
        "refresh()\nrates.refresh()\n"
    )
    g = small(
        tmp_path,
        {
            "feed.py": "def load():\n    return 1\n\n\ndef refresh():\n    load()\n",
            "rates.py": "class Base:\n    def refresh(self):\n        return 1\n\n\n"
            "class Rates(Base):\n    def refresh(self):\n        return 2\n",
            "server.py": server,
        },
    )
    a = edited(g, ("feed.py", "\n\ndef refresh():\n    load()\n", ""))
    assert [(b.path, b.line, b.asks) for b in a.breaks] == [("server.py", 1, "refresh")]
    assert [s.path for s in a.unloaded] == ["server.py"] and a.risk.level == "High"
    # Here the same call finds the inherited one, so nothing is missing.
    own = "\n\nclass Rates(Base):\n    def refresh(self):\n        return 2\n"
    a = edited(g, ("rates.py", own, "\n\nclass Rates(Base):\n    pass\n"))
    assert not a.breaks

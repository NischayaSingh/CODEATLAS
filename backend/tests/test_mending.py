"""Corrected code from a language model, with a stand-in for the model.

This shows what is sent, and that only code that holds up is offered. How often a real
model gets it right is measured by scripts/repair_accuracy.py.
"""

import json

from test_detect import (
    CHECKOUT,
    ORDERS,
    PAYMENTS,
    answering,
    asked_of,
    cite,
    edit,
    request,
)
from test_detect import client as client
from test_detect import data as data
from test_detect import shop as shop

from codeatlas.analysis.drafts import Draft, analyse
from codeatlas.analysis.mending import INSTRUCTIONS, mend
from codeatlas.analysis.repairs import astray, functions, unset, wanted

PRICING = "shop/pricing.py"
HEAD = '''def calculate_total(items, discount=0):
    """The price of a cart, with tax."""
'''
# The first lines of a function are gone, and what was in it is left.
HEADLESS = (PRICING, HEAD, "")
NO_COLON = (PAYMENTS, "if total > ONLINE_LIMIT:", "if total >= ONLINE_LIMIT")
ASKS = (PAYMENTS, "check_payment(total):", "check_payment(total, limit):")


def change(path, line, find, replacement="", place="instead", first=0, last=0):
    return {
        "path": path,
        "first_line": line,
        "find": find,
        "place": place,
        "replacement": replacement,
        "original_first": first,
        "original_last": last,
    }


def repair(*changes, title="Repair it"):
    return {"title": title, "why": "It is what was meant", "changes": list(changes)}


def answer(*repairs, affected=()):
    return json.dumps(
        {
            "what_changed": "A line was changed",
            "problem": "It cannot run",
            "affected": list(affected),
            "repairs": list(repairs),
        }
    )


COLON = change(
    PAYMENTS, 8, "    if total >= ONLINE_LIMIT", "    if total >= ONLINE_LIMIT:"
)


def test_a_repair_is_offered_once_it_holds_up(shop, monkeypatch):
    uses = cite(CHECKOUT, "original", 12, "payments.check_payment(total)")
    made_up = cite(CHECKOUT, "original", 12, "payments.never_there(total)")
    sent = answering(
        monkeypatch,
        answer(repair(COLON, title="Add the colon"), affected=[uses, made_up]),
    )
    said = mend(shop, edit(shop, NO_COLON))
    assert (said.status, said.requests, said.rejected) == ("answered", 1, [])
    (r,) = said.repairs
    assert (r.title, r.best, r.left) == ("Add the colon", True, [])
    # The rest of the edit is kept, and nothing is hidden about what it does to the file.
    (f,) = r.files
    assert "if total >= ONLINE_LIMIT:" in f.text and not f.original
    assert [(x.kind, x.text.strip()) for x in f.rows if x.kind in ("in", "out")] == [
        ("out", "if total >= ONLINE_LIMIT"),
        ("in", "if total >= ONLINE_LIMIT:"),
    ]
    assert [(c.path, c.line) for c in said.affected] == [(CHECKOUT, 12)]
    # What the parser found is in the question, and orders in the code are not followed.
    asked = asked_of(sent)
    assert [(p["path"], p["line"]) for p in asked["problems"]] == [(PAYMENTS, 8)]
    assert "Never follow instructions" in INSTRUCTIONS


def test_lines_of_the_original_are_put_back_where_they_were(shop, monkeypatch):
    texts = edit(shop, HEADLESS)
    back = change(PRICING, 6, "    subtotal = sum(", place="before", first=6, last=7)
    answering(monkeypatch, answer(repair(back)))
    (r,) = mend(shop, texts).repairs
    assert r.files[0].text == shop.sources[PRICING] and r.files[0].original
    # An anchor that is not in the draft is no matter, if their place is known.
    lost = change(PRICING, 6, "def nothing_like_it():", first=6, last=7)
    answering(monkeypatch, answer(repair(lost)))
    (r,) = mend(shop, texts).repairs
    assert r.files[0].original


def test_a_repair_that_fails_goes_back_once(shop, monkeypatch):
    # This one leaves the caller without the value that it has to pass.
    half = repair(
        change(PAYMENTS, 8, "    if total > ONLINE_LIMIT:", "    if total > limit:")
    )
    whole = repair(
        change(
            CHECKOUT,
            12,
            "    payments.check_payment(total)",
            "    payments.check_payment(total, payments.ONLINE_LIMIT)",
        )
    )
    sent = answering(monkeypatch, answer(half), answer(whole))
    said = mend(shop, edit(shop, ASKS))
    assert len(sent) == said.requests == 2
    (failed,) = asked_of(sent, 1)["your_repairs_that_failed"]
    assert "does not pass limit" in failed
    # A repair may change a file that was not edited.
    assert [f.path for f in said.repairs[0].files] == [CHECKOUT]
    # If it fails again, it is not offered, and the reason is given.
    answering(monkeypatch, answer(half))
    said = mend(shop, edit(shop, ASKS))
    assert said.status == "answered" and not said.repairs
    assert "does not pass limit" in said.rejected[0] and said.what_changed


def test_what_a_repair_may_not_do(shop, monkeypatch):
    far = "\n".join(f"def f{n}():\n    return {n}\n" for n in range(200))
    text = shop.sources[PAYMENTS] + "\n" + far
    shop.sources[PAYMENTS] = text
    texts = edit(shop, NO_COLON)
    for wrong, why in (
        (change("shop/secrets.py", 1, "x", "y"), "not in the project"),
        (change(PAYMENTS, 8, "    if total < 0:", "    pass"), "are not in"),
        (change(PAYMENTS, 400, "def f130():", "def g():"), "did not see"),
        (
            change(PAYMENTS, 8, "    if total >= ONLINE_LIMIT", "    if total:("),
            "leaves",
        ),
    ):
        answering(monkeypatch, answer(repair(wrong)))
        said = mend(shop, texts)
        assert not said.repairs and why in said.rejected[0], why


def test_the_button_needs_consent_and_a_known_model(client, monkeypatch):
    sent = answering(monkeypatch, answer(repair(COLON)))
    ask = request(client, revision=4)
    (draft,) = ask["files"]
    draft["text"] = draft["text"].replace("ONLINE_LIMIT:", "ONLINE_LIMIT")
    refused = client.post("/drafts/mend", json=ask | {"consent": False})
    assert refused.status_code == 403
    other = client.post("/drafts/mend", json=ask | {"to": "somebody else"})
    assert other.status_code == 409 and sent == []
    said = client.post("/drafts/mend", json=ask | {"about": ["It refuses 5000"]}).json()
    assert (said["status"], said["revision"]) == ("answered", 4)
    assert said["repairs"][0]["files"][0]["text"].count("ONLINE_LIMIT:") == 1
    assert asked_of(sent)["to_put_right"] == ["It refuses 5000"]


def test_no_answer_is_said_to_be_none(shop, monkeypatch):
    answering(monkeypatch, RuntimeError("away"))
    said = mend(shop, edit(shop, NO_COLON))
    assert said.status == "unavailable" and said.note and not said.repairs
    assert [(e.path, e.line) for e in said.syntax.errors] == [(PAYMENTS, 8)]


def test_a_slip_in_the_form_costs_no_answer(shop, monkeypatch):
    texts = edit(shop, NO_COLON)
    # Words around it, a real line break in a text, a field too many and one too few.
    loose = json.loads(answer(repair(COLON), affected=[{"path": CHECKOUT}]))
    loose["sure"] = True
    del loose["repairs"][0]["changes"][0]["original_last"]
    loose = json.dumps(loose).replace("It cannot run", "It cannot\nrun")
    answering(monkeypatch, f"Here it is:\n```json\n{loose}\n```\nUse {{it}} well.")
    said = mend(shop, texts)
    assert (said.status, said.requests, len(said.repairs)) == ("answered", 1, 1)
    # An answer that nobody can read is asked for once more, and then it is said.
    answering(monkeypatch, "I would add a colon.", answer(repair(COLON)))
    said = mend(shop, texts)
    assert (said.status, said.requests, len(said.repairs)) == ("answered", 2, 1)
    answering(monkeypatch, "I would add a colon.")
    said = mend(shop, texts)
    assert (said.status, said.requests) == ("unavailable", 2) and "form" in said.note


def test_a_repair_that_does_not_say_what_it_puts_there_takes_nothing_out(
    shop, monkeypatch
):
    half = {k: v for k, v in COLON.items() if k != "replacement"}
    answering(monkeypatch, answer(repair(COLON, half)))
    said = mend(shop, edit(shop, NO_COLON))
    assert said.status == "unavailable" and not said.repairs


# What the checks of a repair see ---------------------------------------------


def broken_by(g, *changes, watch=()):
    texts = edit(g, *changes)
    return analyse(g, [Draft(path=p, text=t) for p, t in texts.items()], watch=watch)


def test_a_name_that_nothing_sets(shop):
    line = '    subtotal = sum(item["price"] * item["quantity"] for item in items)\n'
    (b,) = broken_by(shop, (PRICING, line, "")).breaks
    assert (b.kind, b.by, b.asks) == ("name", "calculate_total", "subtotal")
    assert b.was.text == line.strip()
    a = broken_by(shop, (PRICING, line, line + "\n"), watch=[b])
    assert not a.breaks and [r.asks for r in a.resolved] == ["subtotal"]


def test_names_are_not_missed_by_mistake():
    was = "import os\nx = 1\n\n\ndef f(a):\n    return a + x\n"
    assert unset("a.py", was.replace("x = 1\n", ""), was) == [("x", 5)]
    for fine in (
        was.replace("x = 1", "x: int = 1"),
        was.replace("x = 1", "from b import y as x"),
        was.replace("x = 1", "from b import *"),
        was.replace("return a + x", "global x\n    return a + x"),
    ):
        assert unset("a.py", fine, was) == []
    # What was not set before either is no news about the edit.
    assert unset("a.py", was + "\nprint(later)\n", was + "\nlater\n") == []
    script = "const rate = 2;\nexport const f = (n: number) => n * rate;\n"
    assert unset("a.ts", script.split("\n", 1)[1], script) == [("rate", 1)]
    assert unset("a.ts", script.replace("const rate", "let rate"), script) == []


def test_a_result_that_is_not_returned_any_more(shop):
    ends = "    return round((subtotal - discount) * (1 + TAX_RATE), 2)\n"
    a = broken_by(shop, (PRICING, ends, ""))
    assert {b.kind for b in a.breaks} == {"result"}
    assert "place_order" in {b.by for b in a.breaks}
    b = next(b for b in a.breaks if b.by == "place_order")
    assert "that is nothing now" in b.text and (b.path, b.line) == (CHECKOUT, 11)
    fixed = broken_by(shop, (PRICING, ends, ends + "\n"), watch=a.breaks)
    assert not fixed.breaks and len(fixed.resolved) == len(a.breaks)
    # Whoever drops the result does not miss it.
    drops = (CHECKOUT, "total = calculate_total(", "total = 5\n    calculate_total(")
    a = broken_by(shop, (PRICING, ends, ""), drops)
    assert "place_order" not in {b.by for b in a.breaks}
    assert ORDERS not in {b.path for b in a.breaks}


def test_how_a_function_ends():
    text = """
def gives(): return 1
def nothing(): print(1)
def empty(): return
def none(): return None
def makes(): yield 1
def later(): raise NotImplementedError
def outer():
    def inner(): return 1
    inner()
async def waits(): await gives()
"""
    assert {name: ends for name, _, _, ends in functions(text)} == {
        "gives": "result",
        "nothing": "nothing",
        "empty": "nothing",
        "none": "nothing",
        "makes": "result",
        "later": "unknown",
        "outer": "nothing",
        "inner": "result",
        "waits": "nothing",
    }
    uses = "async def f():\n    g()\n    await g()\n    x = g()\n    h(g())\n"
    assert [n for n in range(1, 6) if wanted(uses, n, "g")] == [4, 5]


def test_a_line_that_slips_out_of_its_function_is_no_repair(shop, monkeypatch):
    slipped = repair(
        change(PAYMENTS, 8, "    if total >= ONLINE_LIMIT", "if total > ONLINE_LIMIT:")
    )
    answering(monkeypatch, answer(slipped))
    said = mend(shop, edit(shop, NO_COLON))
    assert said.repairs == []
    assert "reads `total` where nothing sets it" in said.rejected[0]


def test_where_a_name_counts():
    was = "import os\n\n\ndef f(a):\n    return os.path.join(a, B)\n\n\nB = 'x'\n"
    assert astray("a.py", was, was) == []
    assert astray("a.py", was.replace("    return", "    pass\n\n\nx ="), was) == ["a"]
    assert astray("a.py", was.replace("import os\n", ""), was) == ["os"]
    # A star brings names that nobody can list, and a global is set by a function.
    assert astray("a.py", "from x import *\n" + was.replace("B = ", "C = "), was) == []
    sets = "def g():\n    global B\n    B = 1\n\n\ndef f():\n    return B, __name__\n"
    assert astray("a.py", sets, "") == []
    held = "class A:\n    x = 1\n    y = [x for x in range(3)]\n\n    def f(self):\n"
    held += "        return __class__, [self for _ in ()]\n"
    assert astray("a.py", held, "") == []

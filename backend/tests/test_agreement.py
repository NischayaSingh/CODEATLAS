"""The full change report and the panels above it are about the same edit, so they have to
say the same. They did not where an edit is in no function: the score knew of 19 routes and
the report below it of none."""

import pytest
from test_detect import CHECKOUT, ORDERS, PAYMENTS, TEST, edit
from test_detect import data as data
from test_detect import shop as shop

from codeatlas.analysis.drafts import Draft, analyse


def edited(g, *changes):
    texts = edit(g, *changes)
    return analyse(g, [Draft(path=p, text=t) for p, t in texts.items()])


def between(text, first, end="\n\n\n"):
    """A piece of code from its first words up to the next one."""
    at = text.index(first)
    to = text.find(end, at)
    return text[at : to if to > 0 else len(text)]


def cases(g):
    """Edits of each kind that the report had trouble with."""
    route = between(g.sources[ORDERS], '@app.post("/orders")')
    return {
        "a value that is taken out": (PAYMENTS, "ONLINE_LIMIT = 5000", ""),
        "a value that is changed": (
            PAYMENTS,
            "ONLINE_LIMIT = 5000",
            "ONLINE_LIMIT = 9",
        ),
        "an API that is taken out": (ORDERS, route, ""),
        "a function that is taken out": (
            PAYMENTS,
            between(g.sources[PAYMENTS], "def check_payment"),
            "",
        ),
        "a test that is edited": (TEST, "phone call", "phone"),
        "a comment": (CHECKOUT, "\n\n\ndef", "\n\n\n# Said twice.\ndef"),
    }


@pytest.mark.parametrize(
    "case",
    [
        "a value that is taken out",
        "a value that is changed",
        "an API that is taken out",
        "a function that is taken out",
        "a comment",
    ],
)
def test_the_report_says_the_same_as_the_screen(shop, case):
    a = edited(shop, cases(shop)[case])
    r, quiet = a.report, all(e.quiet for e in a.edits)
    assert r.impact.risk == a.risk.score
    assert r.trail_count == len(a.workflows)
    assert r.missing == sum(c.missing for c in r.checks)
    assert r.test_count >= len(r.tests)
    if quiet:
        assert not r.trails and not a.risk.score
        return
    assert r.impact.level == a.risk.level
    # The names in the paths are the routes on the screen.
    shown = {t.steps[0].name for t in r.trails if t.entry}
    assert shown <= {w.entry.name for w in a.workflows} and (shown or not a.workflows)
    # Where no test reaches what is left, it is not said that none is missing.
    if case != "an API that is taken out":
        assert a.tests or r.missing


def test_a_value_that_is_taken_out_still_has_a_report(shop):
    a = edited(shop, cases(shop)["a value that is taken out"])
    assert a.breaks and a.workflows and a.risk.level == "High"
    assert "ONLINE_LIMIT" in a.report.subject
    assert a.report.trails and a.report.trails[0].steps[-1].name == "ONLINE_LIMIT"
    assert a.report.checks


def test_an_api_that_is_gone_is_in_the_report(shop):
    a = edited(shop, cases(shop)["an API that is taken out"])
    assert "POST /orders" in " ".join(w.entry.name for w in a.workflows)
    assert any(s.name == "POST /orders" for t in a.report.trails for s in t.steps)
    assert "gone with this" in a.report.advice


def test_a_test_that_is_edited_is_one_to_run(shop):
    a = edited(shop, cases(shop)["a test that is edited"])
    assert a.tests and a.report.test_count >= 1

"""Which answer to go by for an edit, and that this follows from what was measured."""

import pytest
from test_detect import (
    CHECKOUT,
    PAYMENTS,
    answering,
    cite,
    edit,
    like,
    reply,
)
from test_detect import data as data
from test_detect import shop as shop

from codeatlas.accuracy import deletions, track
from codeatlas.analysis.detect import detect
from codeatlas.analysis.drafts import Draft, analyse
from codeatlas.analysis.trust import record
from codeatlas.analysis.versus import compare

LIMIT = (PAYMENTS, "ONLINE_LIMIT = 5000", "ONLINE_LIMIT = 4321")
LOWER = like(
    change="A smaller order is refused",
    evidence=[cite(PAYMENTS, "draft", 3, "ONLINE_LIMIT = 4321")],
)


def alone(g, *changes):
    texts = edit(g, *changes)
    return analyse(g, [Draft(path=p, text=t) for p, t in texts.items()]).prefer


@pytest.fixture
def both(shop, monkeypatch):
    def asked(said, *changes):
        texts = edit(shop, *changes)
        answering(monkeypatch, said)
        a = analyse(shop, [Draft(path=p, text=t) for p, t in texts.items()])
        return compare(shop, a, detect(shop, texts), texts).prefer

    return asked


def test_what_no_longer_fits_is_for_the_static_analysis(shop, both):
    asks = (PAYMENTS, "check_payment(total):", "check_payment(total, limit):")
    before = alone(shop, asks)
    assert (before.side, before.kind) == ("rules", "broken")
    assert before.why.startswith("1 use of this code no longer fits.")
    # A model that saw nothing, or could not tell, changes nothing about that.
    for said, ends in (
        (reply(reason="Nothing changes", outcome="same"), "did not see it."),
        (reply(reason="I cannot tell", outcome="unclear"), "could not tell."),
    ):
        after = both(said, asks)
        assert after.side == "rules" and after.why.endswith(ends)
    # One that names none of the broken places is told apart from one that does.
    apart = like(
        call_path=[],
        affected_workflow="somewhere",
        evidence=[cite(PAYMENTS, "draft", 6, "def check_payment(total, limit):")],
    )
    assert "names none of these places" in both(reply(apart), asks).why
    assert "names none" not in both(reply(like()), asks).why


def test_whether_a_result_changes_is_for_the_model(shop, both):
    before = alone(shop, LIMIT)
    assert (before.side, before.kind) == ("model", "behaviour")
    assert before.says == "Ask the AI about this edit."
    after = both(reply(LOWER), LIMIT)
    assert after.side == "model" and "only the AI followed the values" in after.why
    # What is not borne out by the code has to be checked first.
    loose = {**LOWER, "evidence": [*LOWER["evidence"], cite(PAYMENTS, "draft", 3, "x")]}
    assert "once you have checked it" in both(reply(loose), LIMIT).says
    same = both(reply(reason="It is the same", outcome="same"), LIMIT)
    assert same.side == "model" and "its opinion, so run a test" in same.why
    unclear = both(reply(reason="I cannot tell", outcome="unclear"), LIMIT)
    assert unclear.side == "neither" and "Neither can tell" in unclear.says


def test_an_import_that_fits_is_not_taken_for_missing(both):
    missing = {**LOWER, "after": "ImportError, as the name is gone"}
    told = both(reply(missing), LIMIT)
    assert told.side == "rules" and "looked up every use and import" in told.why


def test_code_that_cannot_run_or_runs_as_before(shop):
    unread = alone(shop, (PAYMENTS, "check_payment(total):", "check_payment(total:"))
    assert (unread.side, unread.kind, unread.record) == ("rules", "unread", [])
    noted = alone(shop, (CHECKOUT, "\n\n\ndef", "\n\n\n# Said twice.\ndef"))
    assert (noted.side, noted.kind) == ("rules", "quiet")


def test_an_edit_that_was_run_decides_for_who_was_right(shop, both):
    # The one of the guided example: exactly 5000 is refused now.
    told = both(reply(reason="It is the same", outcome="same"))
    assert told.side == "rules" and "This very edit was run" in told.why


def test_the_advice_follows_from_what_was_measured():
    kinds = {k.kind: {s.asks: s for s in k.scores} for k in track().kinds}
    assert kinds.keys() == {"broken", "behaviour"}
    either, places = "Knows whether anything changes", "Names each affected place"

    def share(kind, asks, side):
        s = next(s for k, s in kinds[kind].items() if k.startswith(asks))
        n, of = getattr(s, side), getattr(s, side + "_of")
        assert of, "Without a score there is nothing that the advice could rest on"
        return n / of

    # Where something no longer fits, the rules are at least as good in both.
    for asks in (either, places):
        assert share("broken", asks, "rules") >= share("broken", asks, "model")
    # Where everything fits, the model knows more often whether a result changes.
    assert share("behaviour", either, "model") > share("behaviour", either, "rules")
    taken = deletions().projects
    assert sum(p.exact for p in taken) >= 0.9 * sum(p.deletions for p in taken)
    assert record("broken")[-1].startswith("For ") and len(record("behaviour")) == 3
    assert not record("quiet") and not record("unread")

"""The answer of the model beside the one of the rules, and what running it showed."""

from test_detect import (
    CHECKOUT,
    PAYMENTS,
    answering,
    asked_of,
    cite,
    edit,
    like,
    reply,
    request,
)
from test_detect import client as client
from test_detect import data as data
from test_detect import shop as shop

from codeatlas import workbench
from codeatlas.accuracy import Known, deletions, known, repairs, track
from codeatlas.analysis.detect import detect
from codeatlas.analysis.drafts import Draft, analyse
from codeatlas.analysis.versus import compare, edited, grade_model

BEHAVES = "Does anything behave differently?"
WHERE = "Where would somebody notice?"
FITS = "Which uses do not fit any more?"
LIMIT = {
    "change": "An order of exactly 5000 is refused",
    "trigger": "An order whose total is 5000.00",
    "before": "It is allowed and saved",
    "after": "ValueError is raised, so it is refused",
}


def both(g, monkeypatch, said, *changes):
    texts = edit(g, *changes)
    answering(monkeypatch, said)
    a = analyse(g, [Draft(path=p, text=t) for p, t in texts.items()])
    v = compare(g, a, detect(g, texts), texts)
    return v and {q.asks: q for q in v.questions}, v


def test_an_edit_that_was_run_tells_who_is_right(shop, monkeypatch):
    by, v = both(shop, monkeypatch, reply(like(**LIMIT)))
    assert v.known.changes and v.track
    assert (by[BEHAVES].verdict, by[BEHAVES].model.right) == ("agree", True)
    assert "that were tried" in by[BEHAVES].ran
    assert by[WHERE].model.right and "create_order" in by[WHERE].ran
    # A wrong answer is told to be wrong, by what was seen and not by the rules.
    by, _ = both(shop, monkeypatch, reply(reason="It is the same"))
    assert (by[BEHAVES].model.right, by[BEHAVES].rules.right) == (False, True)
    assert by[BEHAVES].verdict == "differ"


def test_the_rules_can_be_the_ones_that_are_wrong(shop, monkeypatch):
    # The same comparison in other words: the code changes, and what it does does not.
    same = (PAYMENTS, "total > ONLINE_LIMIT", "ONLINE_LIMIT < total")
    by, v = both(shop, monkeypatch, reply(reason="It says the same"), same)
    assert by[BEHAVES].verdict == "differ" and "come out the same" in by[BEHAVES].why
    assert by.keys() == {BEHAVES}
    if v.known:
        assert (by[BEHAVES].model.right, by[BEHAVES].rules.right) == (True, False)


def test_nobody_is_right_or_wrong_about_an_edit_that_was_not_run(shop, monkeypatch):
    other = (PAYMENTS, "ONLINE_LIMIT = 5000", "ONLINE_LIMIT = 4321")
    cited = [cite(PAYMENTS, "draft", 3, "ONLINE_LIMIT = 4321")]
    by, v = both(shop, monkeypatch, reply(like(evidence=cited)), other)
    assert v.known is None
    assert {s.right for q in by.values() for s in (q.model, q.rules)} == {None}


def test_a_use_that_does_not_fit_is_compared(shop, monkeypatch):
    asks = (PAYMENTS, "check_payment(total):", "check_payment(total, limit):")
    by, _ = both(shop, monkeypatch, reply(like()), asks)
    assert by[FITS].verdict == "agree" and by[FITS].rules.places[0].path == CHECKOUT
    alone = like(
        call_path=[],
        affected_workflow="somewhere",
        evidence=[cite(PAYMENTS, "draft", 6, "def check_payment(total, limit):")],
    )
    by, _ = both(shop, monkeypatch, reply(alone), asks)
    assert by[FITS].verdict == "rules" and by[FITS].model.says == ""


def test_both_answers_about_a_syntax_error_stand_side_by_side(shop, monkeypatch):
    broken = (PAYMENTS, "check_payment(total):", "check_payment(total:")
    saw = like(after="SyntaxError when the file is loaded, so no order is taken")
    by, v = both(shop, monkeypatch, reply(saw), broken)
    runs = by["Can this code still run?"]
    assert runs.verdict == "agree" and "never closed" in runs.rules.says
    assert runs.rules.places[0].path == PAYMENTS and v.prefer.side == "rules"
    assert (
        by["For which input, and what happens to it?"].model.says
        and not by["For which input, and what happens to it?"].rules.says
    )
    # A model that overlooks it is not taken for right.
    by, v = both(shop, monkeypatch, reply(like()), broken)
    assert by["Can this code still run?"].verdict == "differ" and v.agree == 0


def test_nothing_is_compared_without_an_answer(shop, monkeypatch):
    assert both(shop, monkeypatch, RuntimeError("away")) == (None, None)


def test_the_comparison_is_made_afterwards(client, monkeypatch):
    sent = answering(monkeypatch, reply(like(**LIMIT)))
    said = client.post("/drafts/detect", json=request(client)).json()
    assert said["versus"]["both"] >= 1
    # The model saw nothing of it, and no answer of the rules.
    assert asked_of(sent).keys() <= {
        "edits",
        "excerpts",
        "test_commands",
        "lookups_left",
        "left_out",
    }

    def fails(*args):
        raise RuntimeError("no")

    # An answer is not lost because it could not be compared.
    monkeypatch.setattr(workbench, "compare", fails)
    said = client.post("/drafts/detect", json=request(client)).json()
    assert said["status"] == "findings" and said["versus"] is None


def test_places_on_the_way_and_around_the_edit_are_named_too(shop, monkeypatch):
    texts = edit(shop)
    a = analyse(shop, [Draft(path=p, text=t) for p, t in texts.items()])
    # The rules reach the function. The class or function around one holds it.
    assert edited(shop, a) == {"check_payment"}
    key = Known(
        id="x",
        title="",
        places=["place_order", "check_payment", "refund"],
        entries=["place_order", "check_payment"],
        changes=True,
        tried=1,
        differing=1,
        examples=[],
    )
    answering(monkeypatch, reply(like(**LIMIT)), reply(like(call_path=[])))
    said = detect(shop, texts)
    # The path of the finding goes through place_order, which feels the edit as well.
    assert grade_model(shop, said, key).found == ["check_payment", "place_order"]
    assert grade_model(shop, said, key).missed == []
    # Whoever says that the edit changes something means the edited code.
    vague = detect(shop, texts)
    assert vague.findings and grade_model(shop, vague, key).found == []
    assert grade_model(shop, vague, key, {"check_payment"}).found == ["check_payment"]


def test_the_saved_scores_add_up(shop):
    t, r = track(), repairs()
    for g in t.groups:
        for s in g.scores:
            assert s.model <= s.model_of <= g.answers
            assert s.rules is None or s.rules <= s.rules_of
        # Without an answer to each edit there is no share, and the screen says so.
        assert g.answers or not any(s.model_of for s in g.scores)
        assert not g.answers or g.asked_on
    assert [g.large for g in t.groups] == sorted((g.large for g in t.groups))[::-1]
    assert sum(g.edits for g in t.groups) == len(t.edits)
    for d in deletions().projects:
        assert d.found <= d.not_loading and d.exact <= d.deletions
        assert d.first_test <= d.first_three <= d.noticed <= d.deletions
        assert d.sure_right <= d.sure
        # Where no test was run, nothing is said about tests.
        assert d.tested or not (d.noticed or d.sure)
    assert sum(g.asked for g in r.groups) == sum(d.asked for d in r.drafts)
    assert all(g.first <= g.any <= g.offered <= g.asked for g in r.groups)
    # The unedited project is no edit that was run.
    assert known(shop.sources) is None
    assert known({**shop.sources, **edit(shop)}).changes


def test_a_model_never_outweighs_a_use_that_is_gone(shop, monkeypatch):
    gone = shop.sources[PAYMENTS]
    gone = gone[gone.index("def check_payment") :]
    for said, verdict in (
        (reply(reason="Nothing changes", outcome="same"), "differ"),
        (reply(reason="I cannot tell", outcome="unclear"), "rules"),
    ):
        by, v = both(shop, monkeypatch, said, (PAYMENTS, gone, ""))
        assert v.breaks and by[BEHAVES].verdict == verdict
        assert by[BEHAVES].rules.says.startswith("Yes.")
        assert "come out the same" not in by[BEHAVES].why
    assert by[BEHAVES].model.says.startswith("It could not tell.")
    assert v.both == 0


def test_naming_some_of_the_places_is_no_other_answer(shop, monkeypatch):
    pricing = shop.sources["shop/pricing.py"]
    first = pricing.index("def calculate_total")
    rest = pricing.index("\ndef ", first) + 1
    gone = ("shop/pricing.py", pricing[first:rest], "")
    line = next(
        i
        for i, r in enumerate(shop.sources[CHECKOUT].splitlines(), 1)
        if "calculate_total(" in r
    )
    quote = shop.sources[CHECKOUT].splitlines()[line - 1].strip()
    said = like(
        affected_workflow="POST /orders",
        also_affected=[],
        call_path=[],
        evidence=[cite(CHECKOUT, "original", line, quote)],
    )
    by, v = both(shop, monkeypatch, reply(said, outcome="differs"), gone)
    assert by[FITS].verdict == "part" and "go by their list" in by[FITS].why
    assert by[WHERE].verdict == "part"
    assert v.part == 2 and v.agree + v.part <= v.both

"""Drafts that a parser cannot read: what is said about them, and what is not asked.

The reported case: an entry of a set of folder names becomes a lone quote. The screen
said that no file was affected, and a model was asked what the edit would do.
"""

from pathlib import Path

import pytest
from test_detect import (
    CHECKOUT,
    PAYMENTS,
    WAS,
    answering,
    asked_of,
    cite,
    like,
    reply,
)
from test_detect import NOW as THEN
from test_detect import client as client
from test_detect import data as data
from test_detect import shop as shop

from codeatlas.analysis.detect import HALF_TYPED, IN_SHORT, INSTRUCTIONS, detect
from codeatlas.analysis.drafts import Draft, analyse
from codeatlas.analysis.syntax import check
from codeatlas.indexing import engine
from codeatlas.indexing.engine import index

ENTRY = '    "site-packages",\n'
FILES = {
    # Lone quotes in the real file are on the line that was reported.
    "engine.py": '''"""Finds the files of a project."""

import subprocess

SKIP = {
    ".git",
    "node_modules",
    "site-packages",
    "dist",
}


def listed(root):
    files = subprocess.check_output(["git", "ls-files", "--exclude-standard"])
    return [p for p in files.split() if not SKIP.intersection(p.split("/"))]
''',
    "api.py": """from engine import listed


def files(root):
    return listed(root)
""",
    "notes.py": """def title():
    return "Notes"


def page():
    return title()
""",
    "test_api.py": """from api import files


def test_files():
    assert files(".") == []
""",
}


@pytest.fixture
def small(tmp_path, data):
    root = tmp_path / "small"
    root.mkdir()
    for path, text in FILES.items():
        (root / path).write_text(text)
    return index(root)


def broken(text):
    assert text.count(ENTRY) == 1
    return text.replace(ENTRY, '    "\n')


BROKEN = broken(FILES["engine.py"])
DELETED = FILES["engine.py"].replace(ENTRY, "")


def body(g, files, revision=0, **more):
    drafts = [{"path": p, "text": t} for p, t in files.items()]
    return {
        "repo": g.id,
        "files": drafts,
        "revision": revision,
        "consent": True,
        "to": "groq/openai/gpt-oss-20b",
        **more,
    }


def found(**changes):
    """An answer about the clean deletion, with what it cites."""
    return like(
        affected_workflow="listed",
        call_path=[],
        evidence=[cite("engine.py", "original", 8, '"site-packages",')],
        **changes,
    )


# The parser ------------------------------------------------------------------


def test_the_reported_line_of_the_real_file():
    source = Path(engine.__file__).read_text()
    line = source[: source.index(ENTRY)].count("\n") + 1
    g = engine.Graph(id="x", name="x", sources={"indexing/engine.py": source})
    said = check(g, {"indexing/engine.py": broken(source)})
    (error,) = said.errors
    assert (error.path, error.line, error.column) == ("indexing/engine.py", line, 5)
    assert error.text.startswith("Unterminated string literal")
    assert error.parser.startswith("Python 3") and error.source == '    "'
    assert error.certain and not error.earlier
    assert said.headline == (
        f"Analysis incomplete — fix the syntax error in engine.py at line {line}"
    )
    assert not check(g, {"indexing/engine.py": source.replace(ENTRY, "")}).errors


def test_where_other_parsers_see_an_error(tmp_path):
    files = {
        "a.ts": "export function pay(sum: number) {\n  return sum;\n}\n",
        "Old.java": "class Old {\n  int one() { return 1; }\n}\n",
        "PAY.cbl": "       IDENTIFICATION DIVISION.\n       PROGRAM-ID. PAY.\n",
    }
    for path, text in files.items():
        (tmp_path / path).write_text(text)
    g = index(tmp_path, persist=False)
    said = check(g, {"a.ts": files["a.ts"].replace("sum;", "“é” sum);")})
    assert [(e.line, e.column > 0, e.certain) for e in said.errors] == [(2, True, True)]
    said = check(g, {"Old.java": files["Old.java"].replace("1; }", "1; ")})
    assert said.errors[0].parser == "Bracket check for Java"
    # What cannot be told is said, rather than taken for good.
    said = check(g, {p: t + "\n" for p, t in files.items()})
    assert not said.errors and not said.headline
    assert {u.path: u.why for u in said.unchecked} == {
        "Old.java": "Only the brackets of Java are checked",
        "PAY.cbl": "CodeAtlas has no syntax check for .cbl files",
    }


def test_a_parser_that_gives_up_is_no_syntax_error(small, monkeypatch):
    monkeypatch.setattr(
        "codeatlas.analysis.syntax.safe_parse", lambda item: (None, "Too deep")
    )
    sent = answering(monkeypatch, reply(reason="No difference"))
    said = detect(small, {"engine.py": DELETED})
    # The file may be correct, so the model is asked, and the doubt is passed on.
    assert len(sent) == 1 and said.status == "none"
    assert [e.certain for e in said.syntax.errors] == [False]
    assert "cannot follow engine.py" in said.syntax.headline


# Invalid ---------------------------------------------------------------------


def test_nothing_is_counted_for_a_draft_that_cannot_be_read(small):
    a = analyse(small, [Draft(path="engine.py", text=BROKEN)])
    assert not a.complete and (a.measured, a.covers) == ("none", [])
    assert not (a.files or a.workflows or a.tests or a.breaks or a.importers)
    assert a.edits[0].problem and not a.edits[0].quiet
    # The indicator that is left says what it lacks.
    assert a.risk.level == "High" and "engine.py cannot be read" in a.risk.provisional
    # What imports it cannot load either, step by step, and that much is certain.
    assert [(s.path, s.loads, s.line, s.steps) for s in a.stopped] == [
        ("api.py", "engine.py", 1, 1),
        ("test_api.py", "api.py", 1, 2),
    ]
    said = {x.key: x.says for x in a.risk.answers}
    assert (said["chance"], said["spread"]) == ("Certain", "Not known")
    assert "2 files cannot load what they need" in a.risk.notes
    # The way back needs no model.
    (mended,) = a.way_back.files
    assert mended.text == FILES["engine.py"] and mended.original
    # Nothing that sounds like an all-clear, and no test that would show anything.
    said = " ".join(c.text for c in a.explanation.claims)
    assert "Unterminated string literal" in said
    for wrong in ("No other file", "Nothing was", "Run ", "SKIP changed"):
        assert wrong not in said
    assert a.report.advice.startswith(a.syntax.headline)
    assert a.report.test_count == 0
    # What was linked before is kept, under a name that says so.
    assert [f.path for f in a.last_readable.files] == ["api.py", "test_api.py"]
    assert [t.place.name for t in a.last_readable.tests] == ["test_files"]
    assert a.last_readable.test_count == 1


def test_the_model_is_asked_about_a_syntax_error_and_not_told(
    small, client, monkeypatch
):
    sent = answering(monkeypatch, reply(found()))
    draft = body(small, {"engine.py": BROKEN}, revision=5)
    # No analysis came before this, and it has to notice all the same.
    said = client.post("/drafts/detect", json=draft).json()
    assert (said["status"], said["revision"]) == ("findings", 5) and len(sent) == 1
    assert said["covers"] == ["engine.py"]
    # What the parser found stands beside the answer, and is not in the question.
    error = said["syntax"]["errors"][0]
    system, user = (m["content"] for m in sent[0]["messages"])
    assert system == INSTRUCTIONS + HALF_TYPED + IN_SHORT
    assert error["text"] not in system + user and "engine.py" not in system
    assert said["versus"]["questions"][0]["asks"] == "Can this code still run?"
    # Both panels and the quick check say the very same.
    quick = client.post("/drafts/check", json=draft).json()
    whole = client.post("/drafts/analyze", json=draft).json()
    assert quick["revision"] == said["syntax"]["revision"] == 5
    assert quick["errors"] == said["syntax"]["errors"] == whole["syntax"]["errors"]
    assert quick["headline"] == said["syntax"]["headline"]
    # Putting the static analysis into words is another thing: it has nothing to tell.
    told = client.post("/drafts/explain", json=draft).json()
    assert len(sent) == 1 and told["mode"] == "offline"
    assert "syntax error" in told["note"]


def test_an_answer_belongs_to_the_text_that_was_sent(small, client, monkeypatch):
    sent = answering(monkeypatch, reply(found()))

    def ask(text, revision):
        draft = body(small, {"engine.py": text}, revision=revision)
        said = client.post("/drafts/detect", json=draft).json()
        return said["status"], said["revision"], bool(said["syntax"]["errors"])

    assert ask(DELETED, 1) == ("findings", 1, False)
    assert ask(BROKEN, 2) == ("findings", 2, True)
    assert ask(DELETED, 3) == ("findings", 3, False)
    assert len(sent) == 3


# Repaired --------------------------------------------------------------------


def test_the_original_line_brings_back_the_baseline(small, client):
    before = client.post("/drafts/analyze", json=body(small, {})).json()
    for text in (BROKEN, FILES["engine.py"]):
        draft = body(small, {"engine.py": text})
        quick = client.post("/drafts/check", json=draft).json()
        after = client.post("/drafts/analyze", json=draft).json()
    assert not quick["errors"] and quick["headline"] == ""
    assert after | {"seconds": 0} == before | {"seconds": 0}
    assert (after["measured"], after["last_readable"]) == ("whole", None)
    assert (after["risk"]["score"], after["risk"]["provisional"]) == (0, "")


def test_taking_the_line_out_can_be_analysed_and_asked(small, monkeypatch):
    a = analyse(small, [Draft(path="engine.py", text=DELETED)])
    assert a.complete and (a.measured, a.covers) == ("whole", ["engine.py"])
    assert [f.path for f in a.files] == ["api.py", "test_api.py"]
    # It used to say that the value changed from SKIP = { to SKIP = {.
    (change,) = a.changes
    assert change.aspects[0].text == 'In its value, "site-packages" was taken out'

    sent = answering(monkeypatch, reply(found(unknowns=[])))
    (guess,) = detect(small, {"engine.py": DELETED}).findings
    asked = asked_of(sent)
    assert asked["edits"][0]["lines"] == ['original 8|     "site-packages",']
    # The model gets the code that uses the set, and with it the other filter there.
    code = "\n".join(x["code"] for x in asked["excerpts"])
    assert "SKIP.intersection" in code and "--exclude-standard" in code
    assert "second check or filter" in sent[0]["messages"][0]["content"]
    # Without a word on what it assumes, its conclusion is a hypothesis.
    assert ["SKIP decides what is let through" in d for d in guess.doubts] == [True]
    answering(monkeypatch, reply(found(unknowns=["Git may leave the folder out"])))
    assert detect(small, {"engine.py": DELETED}).findings[0].doubts == []


# Several files ---------------------------------------------------------------


@pytest.fixture
def mixed(shop):
    """A rule that is edited, and beside it a caller that cannot be read."""
    return {
        PAYMENTS: shop.sources[PAYMENTS].replace(WAS, THEN),
        CHECKOUT: shop.sources[CHECKOUT].replace(
            "def place_order(", "def place_order(("
        ),
    }


def test_a_valid_edit_keeps_its_findings(shop, mixed):
    a = analyse(shop, [Draft(path=p, text=t) for p, t in mixed.items()])
    assert not a.complete and (a.measured, a.covers) == ("part", [PAYMENTS])
    assert [c.name for c in a.changes if c.path == PAYMENTS] == ["check_payment"]
    # The only caller is in the file that cannot be read. So whatever lies behind it
    # was linked once, and is no finding about these drafts.
    assert CHECKOUT not in {h.path for f in a.files for h in f.trace}
    assert "shop/api/orders.py" in {f.path for f in a.last_readable.files}
    assert "checkout.py at line" in a.report.advice
    assert f"about {PAYMENTS} only" in a.report.advice
    said = " ".join(c.text for c in a.explanation.claims)
    assert f"No other file was found to depend on what changed in {PAYMENTS}" in said
    alone = analyse(shop, [Draft(path=PAYMENTS, text=mixed[PAYMENTS])])
    assert alone.measured == "whole" and alone.files


def test_a_verified_mismatch_survives_an_unrelated_error(small):
    renamed = FILES["notes.py"].replace("def title", "def heading")
    drafts = {"notes.py": renamed, "engine.py": BROKEN}
    a = analyse(small, [Draft(path=p, text=t) for p, t in drafts.items()])
    assert [(b.by, b.path) for b in a.breaks] == [("page", "notes.py")]
    assert a.measured == "part" and not a.complete and a.risk.provisional


def test_the_model_is_asked_about_all_edited_files(shop, mixed, monkeypatch):
    sent = answering(monkeypatch, reply(like()))
    said = detect(shop, mixed)
    asked = asked_of(sent)
    assert sorted(e["path"] for e in asked["edits"]) == [CHECKOUT, PAYMENTS]
    assert "place_order((" in str(asked)
    assert said.status == "findings" and said.covers == [CHECKOUT, PAYMENTS]
    assert [e.path for e in said.syntax.errors] == [CHECKOUT]

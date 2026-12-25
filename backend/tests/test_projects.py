"""Adding, describing and removing projects, and questions about them."""

import re

import pytest
from fastapi.testclient import TestClient
from test_regressions import make, named, upload

from codeatlas.analysis.rules import rules_in
from codeatlas.api import app
from codeatlas.assistant import recipes
from codeatlas.assistant.copilot import Question, ask
from codeatlas.indexing.coverage import gap, tally, unread
from codeatlas.indexing.engine import index
from codeatlas.indexing.store import load, repos

__all__ = ["make"]


def said(g, question, selection=""):
    return "\n".join(recipes.answer(g, question, selection)[0])


def test_removing_a_project_keeps_your_own_folder(make):
    client = TestClient(app)
    mine = make("mine", {"a.py": "def one(): pass\n"})
    g = index(mine)
    job = upload(client, {"shop/b.py": "def two(): pass\n", "shop/c/d.py": "x = 1\n"})
    unpacked = next((mine.parent / "data" / "imports").rglob("c")).parent
    inner = index(unpacked / "c")

    # The unpacked copy stays while another project still lies inside it.
    assert client.delete("/repos/" + job["repo"]).status_code == 204
    assert unpacked.exists()
    assert client.delete("/repos/" + inner.id).status_code == 204
    assert not unpacked.exists()

    assert client.delete("/repos/" + g.id).status_code == 204
    assert (mine / "a.py").exists()
    assert repos() == []
    assert client.delete("/repos/" + g.id).status_code == 404
    with pytest.raises(KeyError):
        load(g.id)
    # It can be added again.
    assert index(mine).id == g.id and len(repos()) == 1


def test_other_websites_cannot_remove_a_project(make):
    g = index(make("mine", {"a.py": "x = 1\n"}))
    headers = {"origin": "https://evil.example"}
    assert TestClient(app).delete("/repos/" + g.id, headers=headers).status_code == 403
    assert len(repos()) == 1


def test_unread_languages_are_reported(make):
    assert tally(["a.py", "b.ts", "c.TSX", "d.sol", "e.md"], {".py"}) == {
        "TypeScript": 2,
        "Solidity": 1,
    }
    assert unread({"Go": 1}) == "1 Go file"
    assert unread({"A": 5, "B": 4, "C": 3, "D": 2, "E": 1, "F": 1}) == (
        "5 A, 4 B, 3 C, 2 D and 2 other files"
    )
    assert gap({"JavaScript": 1}, 100) == ""
    g = index(make("app", {"a.py": "def f(): pass\n", "b.sol": "", "ui/c.tsx": ""}))
    client = TestClient(app)
    assert (
        "1 Solidity and 1 TypeScript files"
        in (client.get(f"/repos/{g.id}/stats").json()["gap"])
    )
    report = client.post("/report", json={"repo": g.id, "ids": [named(g, "f")]}).json()
    assert "Solidity" in report["notes"][-1]
    assert "Not read" in said(g, "What does this project do?")


def test_bundled_libraries_are_left_out(make):
    root = make(
        "coin",
        {
            "contracts/foundry.toml": "",
            "contracts/lib/std/vm.py": "def library(): pass\n",
            "lib/own.py": "def own(): pass\n",
        },
    )
    assert list(index(root).sources) == ["lib/own.py"]


def test_sample_code_in_tests_is_not_the_application(make):
    source = """
@RestController
class PayController {
    @PostMapping("/pay")
    String pay() { return "ok"; }
}
"""
    g = index(make("app", {"tests/data/PayController.java": source, "a.py": "x = 1\n"}))
    endpoint = next(n for n in g.nodes.values() if n.kind == "endpoint")
    assert endpoint.layer == "test"
    assert "No API" in said(g, "What are the entry points?")


RULES = {
    "api.py": """
@app.get("/ping")
def ping():
    return "pong"
""",
    "orders.py": """
class Change:
    pass


def uses(x):
    return x


def place(total):
    if total <= 0:
        raise ValueError("Total must be positive")
    return uses(total)


def check_login(user):
    if not user.active:
        raise PermissionError("Account is closed")
""",
    "test_orders.py": "from orders import uses\n\ndef test_uses():\n    uses(1)\n",
}


def test_rules_are_found_wherever_they_are(make):
    g = index(make("shop", RULES))
    # The only API checks nothing, so the answer must look further.
    answer = said(g, "What are the business rules?")
    assert "Total must be positive when `total <= 0`" in answer
    assert "Account is closed" in answer
    assert "Account is closed" not in said(g, "What are the rules of place?")
    assert "No check that refuses" in said(g, "Which rules are in ping?")


def test_a_statement_over_several_lines_is_read_whole(make):
    source = """
def verify(image, score):
    if (
        image.width < MIN_WIDTH
        and image.height < 100
    ):
        raise HTTPException(
            status_code=422,
            detail={
                "error": "TOO_SMALL",
                "message": f"Image is {image.width}px, below {MIN_WIDTH}px",
                "hint": score,
            },
        )
    if score < 40:
        raise HTTPException(
            status_code=403,
        )
    if not image:
        raise ShopError(
            code="NOT_FOUND",
        )
    try:
        save(image)
    except OSError as exc:
        raise HTTPException(status_code=500, detail=str(exc))
"""
    g = index(make("shop", {"a.py": source}))
    found = [(r.text, r.when) for r in rules_in(g, g.nodes[named(g, "verify")])]
    assert found[0] == (
        "Image is …px, below MIN_WIDTHpx",
        "image.width < MIN_WIDTH and image.height < 100",
    )
    assert found[1] == ("Forbidden (HTTP 403)", "score < 40")
    assert found[2] == ("Not found", "not image")
    assert "Server error (HTTP 500)" in found[3][0]


def test_everyday_words_are_not_taken_for_names(make):
    g = index(make("shop", RULES))
    pick = "Select a symbol first"
    for question in (
        "What breaks if I change this?",
        "Who uses this?",
        "What does it depend on?",
        "What is the impact?",
    ):
        assert said(g, question).startswith(pick), question
    assert "uses" in said(g, "Who calls uses?")
    assert "Change" in said(g, "What breaks if I change `Change`?")
    assert "place" in said(g, "What breaks if I change this?", named(g, "place"))


def test_project_wide_questions_have_answers(make):
    g = index(make("shop", RULES))
    missing = said(g, "Which tests are missing?")
    assert "functions are not reached by a test" in missing
    assert "place" in missing and "#orders.uses]]" not in missing
    assert "check_login" in said(g, "How is authentication done?")
    assert "You can ask" in said(g, "hello")
    empty = index(make("bare", {"a.py": "def f():\n    return 1\n"}))
    for question in (
        "What are the entry points?",
        "Which tables are there and who writes them?",
        "How does data flow from API to database?",
        "Explain the transaction workflow",
        "What code is unused?",
        "Are there circular dependencies?",
        "What is the riskiest code to change?",
        "What are the business rules?",
        "Which tests are missing?",
        "Which functions write to the database?",
    ):
        reply = ask(empty, Question(repo=empty.id, question=question))
        assert len(reply.answer_md) > 20, question
        assert not re.search("insufficient|Nothing in the indexed", reply.answer_md)

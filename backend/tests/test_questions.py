"""Ordinary questions get an answer from the code, or say plainly that they got none."""

import pytest

from codeatlas.assistant.copilot import Question, ask
from codeatlas.assistant.recipes import answer
from codeatlas.indexing.samples import SAMPLES, read


@pytest.fixture(scope="module")
def graphs(tmp_path_factory):
    names = ("sample-banking", "sample-shop", "sample-payroll", "sample-tutorial")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("CODEATLAS_DATA", str(tmp_path_factory.mktemp("data")))
        yield {name: read(SAMPLES[name]) for name in names}


def told(graph, question):
    lines, _, _, trace = answer(graph, question, "")
    return "\n".join(lines), trace


@pytest.mark.parametrize(
    "sample, question, expected",
    [
        ("banking", "How is the fee calculated?", ["calculateFee", "0.002", "25.00"]),
        ("banking", "Where is the balance stored?", ["ACCOUNTS"]),
        ("banking", "Is there a limit on transfers?", ["Yes", "LIMIT", "10000"]),
        ("banking", "How does fraud detection work?", ["isSuspicious", "LIMIT"]),
        ("banking", "What happens when the balance is too low?", ["Declined"]),
        ("banking", "What language is this written in?", ["Java"]),
        ("shop", "What is the tax rate?", ["TAX_RATE", "0.2", "calculate_total"]),
        ("shop", "How is tax calculated?", ["calculate_total", "TAX_RATE"]),
        ("shop", "Who refuses large orders?", ["check_payment", "phone call"]),
        ("shop", "How are orders stored?", ["ORDERS", "save_order"]),
        ("payroll", "How is overtime paid?", ["gross_pay", "160.0"]),
        ("payroll", "Where do payslips go?", ["PAYSLIPS.DAT"]),
        ("tutorial", "How is a post deleted?", ["delete", "DELETE FROM post"]),
        ("tutorial", "How are passwords stored?", ["register"]),
    ],
)
def test_an_ordinary_question_is_answered(graphs, sample, question, expected):
    text, trace = told(graphs["sample-" + sample], question)
    assert "match_names" not in trace, text
    for part in expected:
        assert part in text


def test_what_is_not_there_is_not_made_up(graphs):
    text, _ = told(graphs["sample-banking"], "Does it send emails?")
    assert text.startswith("Nothing in this code")


def test_a_check_is_not_answered_with_yes(graphs):
    """It refuses what was asked about, so "yes" would say the opposite."""
    text, _ = told(graphs["sample-banking"], "Can the amount be negative?")
    assert not text.startswith("Yes")


def test_a_search_by_name_is_not_called_an_answer(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path))
    monkeypatch.delenv("CODEATLAS_MODEL", raising=False)
    graph = read(SAMPLES["sample-banking"])

    def grounding(question):
        return ask(graph, Question(repo=graph.id, question=question)).grounding

    assert grounding("How is a customer's money moved?") == "names"
    assert grounding("How is the fee calculated?") == "grounded"

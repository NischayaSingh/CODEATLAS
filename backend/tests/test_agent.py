"""What a model may look up, and how a provider's limits are kept."""

import json
import sys
from types import ModuleType, SimpleNamespace

import pytest

from codeatlas.analysis import wording
from codeatlas.assistant import agent
from codeatlas.assistant.copilot import Question, ask, mend
from codeatlas.indexing.engine import index


@pytest.fixture
def busy(tmp_path, monkeypatch):
    """A project in which everything uses one function, as large projects have."""
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))
    root = tmp_path / "busy"
    root.mkdir()
    long = "".join(f"    n += {i}\n" for i in range(200))
    (root / "core.py").write_text(
        f"def load_user(n):\n{long}    return n\n\n\n"
        "def preload_user_list(n):\n    return load_user(n)\n"
    )
    for i in range(90):
        (root / f"page{i}.py").write_text(
            f"from core import load_user\n\n\ndef show{i}(n):\n    return load_user(n)\n"
        )
    return index(root, persist=False)


def lookup(g, name, lines=40, **args):
    return agent.graph_tools(g, set(), lines)(name, args)


def test_a_busy_function_does_not_flood_the_model(busy):
    key = lookup(busy, "search_symbols", query="load_user")[0]["id"]
    assert key.endswith("core.load_user")
    found = lookup(busy, "get_neighbors", id=key)
    assert len(found["used_by"]) == agent.LINKS and found["left_out"] > 40
    assert found["used_by"][0]["how"] == ["CALLS"]
    assert len(json.dumps(found)) < 10_000
    steps = lookup(busy, "get_exec_path", id=found["used_by"][0]["id"])
    assert steps["links"] == ["0 CALLS 1"] and steps["steps"][1]["id"] == key


def test_code_that_is_cut_says_so(busy):
    key = lookup(busy, "search_symbols", query="load_user")[0]["id"]
    short, more = (lookup(busy, "get_source", n, id=key) for n in (40, 150))
    assert len(short["source"]) == 40 and short["cut"] == "It goes on to line 202."
    assert len(more["source"]) == 150
    whole = lookup(busy, "get_source", 300, id=key)
    assert whole["source"][-1] == "    return n" and "cut" not in whole


def test_a_search_takes_several_words_and_puts_the_exact_name_first(busy):
    names = [n.name for n in agent.search(busy, "user load")]
    assert set(names) == {"load_user", "preload_user_list"}
    assert agent.search(busy, "load_user")[0].name == "load_user"
    assert agent.search(busy, "nothing like it") == []


class Limit(Exception):
    status_code = 429

    def __init__(self, seconds):
        self.litellm_response_headers = {"retry-after": seconds}


@pytest.fixture
def provider(monkeypatch):
    """Set `replies` to what a provider says in turn: text, a lookup or an error."""
    stand_in = SimpleNamespace(replies=[], asked=[], slept=[])

    def completion(**asked):
        stand_in.asked.append(asked)
        said = stand_in.replies.pop(0)
        if isinstance(said, Exception):
            raise said
        text, calls, why = said if isinstance(said, tuple) else (said, [], "stop")
        calls = [
            SimpleNamespace(
                id=str(i),
                function=SimpleNamespace(name=name, arguments=json.dumps(args)),
            )
            for i, (name, args) in enumerate(calls)
        ]
        message = SimpleNamespace(
            content=text, tool_calls=calls, model_dump=lambda **_: {"role": "assistant"}
        )
        return SimpleNamespace(
            choices=[SimpleNamespace(message=message, finish_reason=why)]
        )

    library = ModuleType("litellm")
    library.completion = completion
    monkeypatch.setitem(sys.modules, "litellm", library)
    monkeypatch.setenv("CODEATLAS_MODEL", "groq/some-model")
    monkeypatch.setattr(agent.time, "sleep", stand_in.slept.append)
    return stand_in


def answer(g):
    return ask(g, Question(repo=g.id, question="Who loads a user?"))


FIND = ("", [("search_symbols", {"query": "load_user"})], "tool_calls")
GOOD = "[[node:function:py:core.py#core.load_user]] does."


def test_a_short_limit_is_waited_for(busy, provider):
    provider.replies = [FIND, Limit("7"), GOOD]
    a = answer(busy)
    assert (a.mode, a.answer_md) == ("model", GOOD)
    assert provider.slept == [8]


def test_a_long_limit_is_told_and_not_waited_for(busy, provider):
    provider.replies = [Limit("240")]
    a = answer(busy)
    assert a.mode == "offline" and a.answer_md and not provider.slept
    assert "limit is used up. Try again in 4 minutes." in a.note


def test_waiting_ends_even_if_the_limit_does_not(busy, provider):
    provider.replies = [Limit("9")] * 5
    assert answer(busy).mode == "offline"
    assert provider.slept == [10, 10]


def test_an_answer_that_was_cut_off_is_not_shown(busy, provider):
    half = (GOOD + " It also", [], "length")
    provider.replies = [FIND, half, GOOD]
    assert answer(busy).answer_md == GOOD
    assert provider.asked[-1]["messages"][-1]["content"] == agent.CUT
    provider.replies = [FIND, half, half]
    busy.name = "another"  # Else the first answer would be found again.
    assert answer(busy).mode == "offline"


def test_a_question_takes_few_requests(busy, provider):
    many = ("", FIND[1] * 3, "tool_calls")
    provider.replies = [many, many, GOOD]
    a = answer(busy)
    assert a.mode == "model" and len(provider.asked) == 3
    # Four lookups in all. The last request offers none.
    assert a.tool_trace[-5:] == ["get_neighbors"] + ["search_symbols"] * 4
    assert "tools" not in provider.asked[-1]
    assert provider.asked[0]["reasoning_effort"] == "low"


def test_a_citation_is_mended_only_when_file_and_name_are_right():
    api = "endpoint:py:shop/api.py#GET /orders/{id}"
    pay = "function:py:shop/pay.py#shop.pay.check"
    shown = {api, pay, "paragraph:cbl:a.cbl#MAIN"}
    for written in (
        f"[[node:{api}]] and [[node:{pay}]].",
        # Without its first word, or with another kind or another way to write the path.
        f"[[{api}]] and [[{pay}]].",
        f"[[node:{api.replace('endpoint', 'file')}]] and "
        f"[[node:{pay.replace('shop/pay.py', 'shop.pay.py')}]].",
    ):
        assert mend(written, shown) == f"[[node:{api}]] and [[node:{pay}]]."
    # The same name in another file is another thing.
    other = "[[node:paragraph:cbl:b.cbl#MAIN]] and `rows[[0]]`"
    assert mend(other, shown) == other
    # So is a name that means two things.
    twice = {"class:py:a.py#a.x", "function:py:a.py#a.x"}
    assert "module:py" in mend("[[node:module:py:a.py#a.x]]", twice)


def test_only_a_limit_is_waited_for():
    assert wording.pause(Limit("2")) == 3 and wording.pause(Limit("soon")) == 0
    assert wording.pause(ValueError()) == 0

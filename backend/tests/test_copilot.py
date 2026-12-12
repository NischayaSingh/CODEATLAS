from pathlib import Path

from codeatlas.assistant.copilot import Question, ask, validate
from codeatlas.indexing.engine import index


def test_recipes(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path))
    g = index(Path(__file__).parent / "fixtures/py_golden")
    selection = next(n.id for n in g.nodes.values() if n.name == "validate")
    for question in [
        "Explain the complete transaction workflow",
        "Which modules are affected if validate changes?",
        "Explain dependencies of validate",
    ]:
        q = Question(repo=g.id, selection=selection, question=question)
        answer = ask(g, q)
        assert answer.grounding == "grounded"
        assert ask(g, q).cached
    assert validate(g, "[[node:fake]]", set())[2] == "ungrounded"
    # An absent directed path must yield an evidence gap.
    r = ask(g, Question(repo=g.id, question="How does data flow from API to database?"))
    assert not r.evidence_node_ids
    web = (
        index(Path(__file__).parents[2] / "demo/flask/examples/tutorial")
        if (Path(__file__).parents[2] / "demo/flask/examples/tutorial").exists()
        else None
    )
    if web:
        assert (
            ask(
                web,
                Question(
                    repo=web.id, question="How does data flow from API to database?"
                ),
            ).grounding
            == "grounded"
        )


def test_reject_reversed_relationship(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path))
    g = index(Path(__file__).parent / "fixtures/py_golden")
    e = next(e for e in g.edges if e.kind == "CALLS" and e.resolution == "exact")
    text, _, ground = validate(
        g, f"[[node:{e.dst}]] calls [[node:{e.src}]]", {e.dst, e.src}
    )
    assert "unsupported relationship" in text and ground != "grounded"

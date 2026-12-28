from codeatlas import api
from codeatlas.assistant.copilot import Question, ViewContext, ask
from codeatlas.models import Edge, Graph, Node


def test_cycle_members_and_view_context(monkeypatch):
    domain = Node(id="d", name="Billing", qualname="Billing", kind="domain", lang="")
    nodes = {
        n.id: n
        for n in [
            domain,
            *(
                domain.model_copy(update={"id": i, "kind": "function", "name": i})
                for i in "abc"
            ),
        ]
    }

    def edge(a, b, kind):
        return Edge(
            id=a + b,
            src=a,
            dst=b,
            kind=kind,
            confidence=1,
            resolution="exact",
            evidence=[],
        )

    graph = Graph(
        id="repo",
        name="Repository",
        nodes=nodes,
        edges=[
            edge("a", "b", "CALLS"),
            edge("b", "a", "CALLS"),
            edge("b", "c", "CONTAINS"),
        ],
    )
    monkeypatch.setattr(api, "graph_for", lambda _: graph)
    assert api.dependency_cycles("repo") == [["a", "b"]]
    answer = ask(
        graph,
        Question(
            repo="repo",
            question="Explain this view",
            selection="a",
            view=ViewContext(mode="Explore", level=3, domains=["d", "missing"]),
        ),
    )
    lines = answer.answer_md.splitlines()
    assert len(lines) == 3
    assert (
        "Code level" in lines[0]
        and "Billing" in lines[1]
        and "a is selected" in lines[2]
    )

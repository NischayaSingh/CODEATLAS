"""Index the demo corpora and prewarm answers using only local graph evidence."""

from pathlib import Path

from codeatlas.copilot import Question, ask
from codeatlas.engine import index


def main():
    for root in [
        Path("demo/flask/examples/tutorial"),
        Path("demo/carddemo/app"),
        Path("demo/transactions"),
        Path("demo/django/django"),
    ]:
        if not root.is_dir():
            continue
        g = index(root)
        print(
            f"{g.name}: {len(g.sources)} files, {len(g.nodes)} symbols, {len(g.edges)} relationships"
        )
        if root.name == "django":
            continue
        choice = next(
            (n.id for n in g.nodes.values() if n.kind in {"program", "function"}), ""
        )
        questions = [
            "Explain the complete customer-transaction workflow",
            "Which modules are affected if this changes?",
            "How does data flow from API to database?",
            "What are the dependencies of COACTUPC?",
        ]
        for question in questions:
            ask(g, Question(repo=g.id, selection=choice, question=question))


if __name__ == "__main__":
    main()

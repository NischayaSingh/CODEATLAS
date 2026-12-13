"""Index the demo repositories and warm the two application demos for Copilot."""

import os
from pathlib import Path
from time import perf_counter

from codeatlas.assistant.copilot import Question, ask
from codeatlas.indexing.engine import index
from demo_history import build as banking_history

# Match the Copilot suggestion text and the initial (empty) UI selection.
QUESTIONS = (
    "Explain the transaction workflow",
    "Which modules are affected if this changes?",
    "How does data flow from API to database?",
    "Explain dependencies of this selection",
)
APPLICATIONS = (Path("demo/carddemo"), Path("demo/healthchecks"))


def main():
    for root in (
        *APPLICATIONS,
        Path("demo/flask/examples/tutorial"),
        Path("demo/carddemo/app"),
        Path("demo/transactions"),
        # A copy of demo/banking-java with a sample Git history.
        banking_history(),
        Path("demo/fortran-payroll"),
        Path("demo/django/django"),
    ):
        started = perf_counter()
        graph = index(root)
        print(
            f"{root}: {len(graph.sources):,} files, {len(graph.nodes):,} symbols, "
            f"{len(graph.edges):,} relationships, {perf_counter() - started:.2f} seconds"
        )
        if root in APPLICATIONS and os.getenv("CODEATLAS_MODEL", "").strip():
            for question in QUESTIONS:
                ask(graph, Question(repo=graph.id, question=question))


if __name__ == "__main__":
    main()

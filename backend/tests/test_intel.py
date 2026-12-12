from pathlib import Path

from codeatlas.analysis.intel import diff_nodes, directions, impact
from codeatlas.indexing.engine import index


def test_change_and_directions(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path))
    g = index(Path(__file__).parent / "fixtures/py_golden")
    lookup = {n.qualname: n.id for n in g.nodes.values()}
    src = lookup["POST /transactions"]
    dst = lookup["app.domain.amount.validate"]
    report = impact(g, [dst])
    assert src in report.entries
    assert {g.nodes[a.id].name for a in report.affected if a.distance == 1} == {
        "prepare",
        "payment",
    }
    route = directions(g, src, dst)[0]
    assert route.directed and route.nodes[0] == src and route.nodes[-1] == dst
    assert dst in diff_nodes(g, "+++ b/app/domain/amount.py\n@@ -2 +2 @@")


def test_diff_excludes_unchanged_context(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path))
    graph = index(Path(__file__).parent / "fixtures/py_golden")
    diff = """--- a/app/data/ledger.py
+++ b/app/data/ledger.py
@@ -5,5 +5,5 @@
     return Transaction(amount)
 
 
 def save(session, item: Transaction):
-    session.add(item)
+    session.merge(item)
"""
    assert {graph.nodes[i].name for i in diff_nodes(graph, diff)} == {"save"}

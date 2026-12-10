from pathlib import Path

from codeatlas.engine import index
from codeatlas.intel import diff_nodes, directions, impact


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

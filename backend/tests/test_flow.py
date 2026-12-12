from pathlib import Path

from codeatlas.indexing.engine import index
from codeatlas.views.flow import cfg


def test_drill_three_levels(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path))
    g = index(Path(__file__).parent / "fixtures/py_golden")
    name = "app.api.routes.create_transaction"
    for target in [
        "app.services.payment.Payment.post",
        "app.services.payment.Payment.post.prepare",
        "app.domain.amount.validate",
    ]:
        n = next(n for n in g.nodes.values() if n.qualname == name)
        chart = cfg(g, n.id)
        assert all(
            g.sources[n.path].splitlines()[s.line - 1].strip() == s.label
            for s in chart.stops
        )
        assert target in {g.nodes[c].qualname for s in chart.stops for c in s.callees}
        name = target

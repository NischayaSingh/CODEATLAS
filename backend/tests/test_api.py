from fastapi.testclient import TestClient

from codeatlas.api import app


def test_health():
    assert TestClient(app).get("/health").json() == {"status": "ready"}


def test_ten_source_round_trips(monkeypatch, tmp_path):
    import random
    from pathlib import Path

    from codeatlas.engine import index

    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path))
    g = index(Path(__file__).parent / "fixtures/py_golden")
    client = TestClient(app)
    symbols = [n for n in g.nodes.values() if n.kind in {"method", "function", "class"}]
    for n in random.Random(42).sample(symbols, 10):
        args = {"repo": g.id, "path": n.path}
        text = client.get(
            "/source", params={**args, "start": n.start_line, "end": n.end_line}
        ).json()["text"]
        assert n.name in text.splitlines()[0]
        assert (
            client.get("/locate", params={**args, "line": n.start_line}).json()["id"]
            == n.id
        )

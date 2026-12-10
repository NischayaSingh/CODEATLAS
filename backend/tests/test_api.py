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


def test_exports_and_edit(tmp_path, monkeypatch):
    import xml.etree.ElementTree as ET

    from codeatlas.engine import index

    root = tmp_path / "repo"
    root.mkdir()
    (root / "core.py").write_text("def price():\n    return 1\n")
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))
    g = index(root)
    c = TestClient(app)
    for fmt in ["svg", "html", "md", "json", "mermaid"]:
        response = c.post("/export", json={"repo": g.id, "format": fmt})
        assert response.status_code == 200
        if fmt == "svg":
            assert ET.fromstring(response.text).tag.endswith("svg")
        if fmt == "html":
            assert "onwheel" in response.text and 'src="http' not in response.text
    payload = {
        "repo": g.id,
        "path": "core.py",
        "original": g.sources["core.py"],
        "text": "def total():\n    return 2\n",
    }
    assert c.put("/source", json=payload).status_code == 200
    assert c.put("/source", json=payload).status_code == 409
    assert c.get("/search", params={"repo": g.id, "q": "total"}).json()

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from codeatlas.api import app


def test_health():
    assert TestClient(app).get("/health").json() == {"status": "ready"}


def test_ten_source_round_trips(monkeypatch, tmp_path):
    import random
    from pathlib import Path

    from codeatlas.indexing.engine import index

    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path))
    monkeypatch.setenv("CODEATLAS_ENABLE_WORKSPACE", "1")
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

    from codeatlas.indexing.engine import index

    root = tmp_path / "repo"
    root.mkdir()
    (root / "core.py").write_text("def price():\n    return 1\n")
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("CODEATLAS_ENABLE_WORKSPACE", "1")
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


def test_incremental_matches_rebuild(tmp_path, monkeypatch):
    from codeatlas.indexing.engine import index

    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "db"))
    root = tmp_path / "sample"
    root.mkdir()
    f = root / "main.py"
    f.write_text("def cost():\n    return 5\n")
    old = index(root)
    f.write_text("def cost():\n    return 10\n\n")
    new = index(root)
    assert old.sources["main.py"] != new.sources["main.py"]
    assert new.nodes == index(root, persist=False).nodes
    f.write_text("def cost():\n    return tax()\ndef tax():\n    return 2\n")
    assert any(e.kind == "CALLS" for e in index(root).edges)


def test_zip_job_and_traversal(tmp_path, monkeypatch):
    import io
    from zipfile import ZipFile

    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "db"))
    monkeypatch.setenv("CODEATLAS_ENABLE_WORKSPACE", "1")
    with TestClient(app) as client:
        for path, expected in [("project/app.py", "done"), ("../escaped.py", "failed")]:
            archive = io.BytesIO()
            with ZipFile(archive, "w") as z:
                z.writestr(path, "def main():\n    return 1\n")
            job = client.post(
                "/repos/upload", files={"file": ("sample.zip", archive.getvalue())}
            ).json()
            with client.websocket_connect("/ws/jobs/" + job["id"]) as ws:
                while True:
                    update = ws.receive_json()
                    if update["state"] in {"done", "failed"}:
                        break
            assert update["state"] == expected
            if expected == "done":
                graph = client.get("/repos/" + update["repo"] + "/graph").json()
                assert any(n["name"] == "main" for n in graph["nodes"])
    assert not (tmp_path / "db" / "imports" / "escaped.py").exists()


def test_hosted_workspace_routes_are_disabled(monkeypatch, tmp_path):
    monkeypatch.delenv("CODEATLAS_ENABLE_WORKSPACE", raising=False)
    data = tmp_path / "data"
    monkeypatch.setenv("CODEATLAS_DATA", str(data))

    with TestClient(app) as client:
        for method, path in [
            ("POST", "/repos"),
            ("POST", "/repos/upload"),
            ("GET", "/jobs/example"),
            ("GET", "/source"),
            ("PUT", "/source"),
        ]:
            assert client.request(method, path).status_code == 403
        assert client.get("/health").json() == {"status": "ready"}
        for path in ["/ws/jobs/example", "/ws/repos/example"]:
            with (
                pytest.raises(WebSocketDisconnect) as exc,
                client.websocket_connect(path),
            ):
                pytest.fail("Workspace WebSocket accepted an unauthorised connection")
            assert exc.value.code == 1008

    assert not data.exists()

"""The Vercel entry point, with its storage and the GitHub download replaced."""

import importlib.util
import io
import sys
import zipfile
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from codeatlas.indexing import store


@pytest.fixture
def hosted(monkeypatch, tmp_path):
    # The entry point overwrites this variable, so have it restored afterwards.
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path))
    stored = {}
    blob = ModuleType("vercel.blob.sync")
    blob.put_blob = lambda path, body, access: stored.update({path: body})
    blob.delete_blob = lambda paths: [stored.pop(p) for p in paths]
    blob.get_blob = lambda path, access: SimpleNamespace(body=stored[path])
    blob.query_blobs = lambda prefix: [
        SimpleNamespace(pathname=p) for p in list(stored) if p.startswith(prefix)
    ]
    for name in ("vercel", "vercel.blob"):
        monkeypatch.setitem(sys.modules, name, ModuleType(name))
    monkeypatch.setitem(sys.modules, "vercel.blob.sync", blob)
    monkeypatch.setattr(sys, "path", list(sys.path))
    file = Path(__file__).parents[2] / "api" / "index.py"
    spec = importlib.util.spec_from_file_location("hosted_index", file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.stored = stored
    yield module
    store.workspace.set(None)
    store.snapshot.cache_clear()


def visitor(hosted):
    return TestClient(hosted.app, base_url="https://codeatlas.example")


def zipped(files):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        for path, text in files.items():
            z.writestr(path, text)
    return data.getvalue()


def names(client):
    return [r["name"] for r in client.get("/api/repos").json()]


def test_projects_are_private_and_can_be_removed(hosted):
    mine, other = visitor(hosted), visitor(hosted)

    def upload(files):
        file = ("shop.zip", zipped(files))
        return mine.post("/api/repos/upload", files={"file": file})

    first = upload({"shop/a.py": "def one(): pass\n"}).json()
    assert first["note"] == ""
    second = upload({"shop/b.py": "def two(): pass\n", "shop/c.sol": "", "d.ts": ""})
    assert "1 Solidity and 1 TypeScript files" in second.json()["note"]
    # Two uploads may share a file name; links go by name, so each has its own.
    assert sorted(names(mine)) == ["shop", "shop 2"]
    assert names(other) == []
    key = first["repo"]
    assert other.delete("/api/repos/" + key).status_code == 404
    assert mine.delete("/api/repos/" + key).status_code == 204
    assert names(mine) == ["shop"]
    assert mine.get(f"/api/repos/{key}/graph").status_code == 404
    refused = upload({"index.js": "x"})
    assert refused.status_code == 422
    assert "It has 1 JavaScript file, which" in refused.json()["detail"]


def test_importing_a_repository_again_replaces_it(hosted, monkeypatch):
    files = {}

    class Reply:
        status_code = 200

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def iter_bytes(self):
            return iter([zipped(files)])

    monkeypatch.setattr(hosted.httpx, "stream", lambda *a, **k: Reply())
    client = visitor(hosted)

    def fetch(url, text):
        files["shop/a.py"] = text
        return client.post("/api/repos", json={"url": url}).json()["repo"]

    fetch("https://github.com/acme/shop", "def old(): pass\n")
    key = fetch("https://github.com/Acme/Shop.git", "def new(): pass\n")
    assert [r["id"] for r in client.get("/api/repos").json()] == [key]
    graph = client.get(f"/api/repos/{key}/graph").json()
    assert "new" in {n["name"] for n in graph["nodes"]}
    # Another owner's project of the same name is another project.
    fetch("https://github.com/other/shop", "def third(): pass\n")
    assert len(names(client)) == 2


def test_a_map_from_an_older_version_is_read_again(hosted, monkeypatch):
    client = visitor(hosted)
    file = ("shop.zip", zipped({"shop/a.py": "def one(): pass\n"}))
    with monkeypatch.context() as earlier:
        earlier.setattr(
            hosted.sys.modules["codeatlas.indexing.engine"], "VERSION", "v1"
        )
        key = client.post("/api/repos/upload", files={"file": file}).json()["repo"]
    store.snapshot.cache_clear()
    graph = client.get(f"/api/repos/{key}/graph")
    assert graph.status_code == 200
    (path,) = hosted.stored
    assert store.snapshot(path).version == store.VERSION
    assert store.snapshot(path).id == key


def test_github_links(hosted, monkeypatch):
    asked = []

    def download(owner, name):
        asked.append((owner, name))
        return hosted.Job(id="1", state="done", message="")

    monkeypatch.setattr(hosted, "download", download)
    client = TestClient(hosted.app)

    def post(url, path=""):
        reply = client.post("/api/repos", json={"url": url, "path": path})
        return reply.status_code

    for url in (
        "https://github.com/acme/shop",
        "https://github.com/acme/shop.git",
        "https://github.com/acme/shop/tree/main/src",
        " github.com/acme/shop/ ",
    ):
        assert post(url) == 200
    assert asked == [("acme", "shop")] * 4
    for url in ("https://evil.example/acme/shop", "https://github.com/acme", ""):
        assert post(url) == 400
    assert post("https://github.com/acme/shop", "/etc") == 400
    assert len(asked) == 4

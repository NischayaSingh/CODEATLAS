"""The Vercel entry point, with its storage and the GitHub download replaced."""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def hosted(monkeypatch, tmp_path):
    # The entry point overwrites this variable, so have it restored afterwards.
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path))
    blob = ModuleType("vercel.blob.sync")
    blob.put_blob = lambda *args, **options: None
    for name in ("vercel", "vercel.blob"):
        monkeypatch.setitem(sys.modules, name, ModuleType(name))
    monkeypatch.setitem(sys.modules, "vercel.blob.sync", blob)
    monkeypatch.setattr(sys, "path", list(sys.path))
    file = Path(__file__).parents[2] / "api" / "index.py"
    spec = importlib.util.spec_from_file_location("hosted_index", file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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

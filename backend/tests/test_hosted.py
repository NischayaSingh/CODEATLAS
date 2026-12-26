"""The Vercel entry point, with its storage and the GitHub download replaced."""

import gzip
import importlib.util
import io
import json
import subprocess
import sys
import zipfile
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from codeatlas.analysis import remote
from codeatlas.indexing import store


@pytest.fixture
def hosted(monkeypatch, tmp_path):
    # The entry point overwrites this variable, so have it restored afterwards.
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path))
    stored = {}
    blob = ModuleType("vercel.blob.sync")
    asked = []
    blob.put_blob = lambda path, body, access, allow_overwrite=False: stored.update(
        {path: body}
    )
    blob.delete_blob = lambda paths: [stored.pop(p) for p in paths]
    blob.get_blob = lambda path, access: SimpleNamespace(body=stored[path])
    blob.query_blobs = lambda prefix: (
        asked.append(prefix)
        or [SimpleNamespace(pathname=p) for p in list(stored) if p.startswith(prefix)]
    )
    for name in ("vercel", "vercel.blob"):
        monkeypatch.setitem(sys.modules, name, ModuleType(name))
    monkeypatch.setitem(sys.modules, "vercel.blob.sync", blob)
    monkeypatch.setattr(sys, "path", list(sys.path))
    file = Path(__file__).parents[2] / "api" / "index.py"
    spec = importlib.util.spec_from_file_location("hosted_index", file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.stored, module.asked = stored, asked
    yield module
    store.workspace.set(None)
    store.shelf.clear()
    remote.version.cache_clear()
    remote.recent.cache_clear()
    store.listed.clear()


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
    second = upload({"shop/b.py": "def two(): pass\n", "shop/c.rb": "", "d.go": ""})
    assert "1 Go and 1 Ruby files" in second.json()["note"]
    # Two uploads may share a file name; links go by name, so each has its own.
    assert sorted(names(mine)) == ["shop", "shop 2"]
    assert names(other) == []
    key = first["repo"]
    assert other.delete("/api/repos/" + key).status_code == 404
    assert mine.delete("/api/repos/" + key).status_code == 204
    assert names(mine) == ["shop"]
    assert mine.get(f"/api/repos/{key}/graph").status_code == 404
    refused = upload({"index.rb": "x"})
    assert refused.status_code == 422
    assert "It has 1 Ruby file, which" in refused.json()["detail"]


def test_code_can_be_read_by_its_owner_only(hosted):
    mine, other = visitor(hosted), visitor(hosted)
    file = ("shop.zip", zipped({"shop/a.py": "def one(): pass\n"}))
    key = mine.post("/api/repos/upload", files={"file": file}).json()["repo"]
    where = f"/api/source?repo={key}&path=a.py"
    assert mine.get(where).json()["text"] == "def one(): pass\n"
    assert mine.get(where.replace("a.py", "../a.py")).status_code == 404
    assert other.get(where).status_code == 404
    edit = {"repo": key, "path": "a.py", "original": "", "text": "x = 1\n"}
    assert mine.put("/api/source", json=edit).status_code in (403, 405)


def test_a_symbolic_link_in_a_zip_is_left_out(hosted):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        z.writestr("shop/a.py", "def one(): pass\n")
        link = zipfile.ZipInfo("shop/b.py")
        link.external_attr = 0o120777 << 16
        z.writestr(link, "/etc/passwd")
    client = visitor(hosted)
    file = ("shop.zip", data.getvalue())
    reply = client.post("/api/repos/upload", files={"file": file})
    assert reply.json()["message"] == "Indexed 1 files"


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
    store.shelf.clear()
    graph = client.get(f"/api/repos/{key}/graph")
    assert graph.status_code == 200
    (path,) = hosted.stored
    assert store.snapshot(path).version == store.VERSION
    assert store.snapshot(path).id == key
    # The new map is kept, so the next server does not read the project once more.
    kept = json.loads(gzip.decompress(hosted.stored[path]))
    assert (kept["version"], kept["id"]) == (store.VERSION, key)


def test_a_copy_from_before_a_language_was_read_says_so(hosted):
    client = visitor(hosted)
    file = ("shop.zip", zipped({"shop/a.py": "def one(): pass\n"}))
    key = client.post("/api/repos/upload", files={"file": file}).json()["repo"]
    (path,) = hosted.stored
    old = json.loads(gzip.decompress(hosted.stored[path]))
    old |= {"version": "v1", "skipped": {"TypeScript": 40}}
    hosted.stored[path] = gzip.compress(json.dumps(old).encode())
    store.shelf.clear()
    body = {"repo": key, "ids": ["function:py:a.py#a.one"]}
    report = client.post("/api/report", json=body).json()
    assert "before CodeAtlas could read 40 TypeScript files" in report["notes"][-1]


def test_storage_is_not_listed_for_every_request(hosted):
    client = visitor(hosted)
    file = ("shop.zip", zipped({"shop/a.py": "def one(): pass\n"}))
    key = client.post("/api/repos/upload", files={"file": file}).json()["repo"]
    client.get(f"/api/repos/{key}/graph")
    hosted.asked.clear()
    for _ in range(5):
        assert client.get(f"/api/repos/{key}/graph").status_code == 200
    assert hosted.asked == []
    # The menu is always up to date, also on a server that did not see the change.
    assert names(client) == ["shop"] and len(hosted.asked) == 1


def test_a_large_zip_arrives_in_pieces(hosted):
    client, other = visitor(hosted), visitor(hosted)
    data = zipped({"big/a.py": "def one(): pass\n", "big/node_modules/x.py": "y = 1\n"})
    upload = "/api/uploads/" + "ab" * 16
    half = len(data) // 2
    assert client.put(upload + "/0", content=data[:half]).status_code == 204
    assert client.put(upload + "/1", content=data[half:]).status_code == 204
    assert names(client) == []
    # The parts are private too.
    assert other.post(upload, json={"name": "big.zip", "count": 2}).status_code >= 400
    client.put("/api/uploads/" + "cd" * 16 + "/0", content=b"left behind")
    done = client.post(upload, json={"name": "big.zip", "count": 2}).json()
    assert (done["state"], done["message"]) == ("done", "Indexed 1 files")
    assert names(client) == ["big"]
    assert [p for p in hosted.stored if p.startswith("pieces/")] == []
    # Nothing outside the limits is stored.
    for path, body in (
        (upload + "/99", b"x"),
        (upload + "/0", b""),
        ("/api/uploads/..%2f/0", b"x"),
        ("/api/uploads/short/0", b"x"),
    ):
        assert client.put(path, content=body).status_code in (400, 404, 405, 413)
    client.put(upload + "/0", content=b"not a zip")
    assert client.post(upload, json={"name": "x", "count": 1}).status_code == 400
    assert not [p for p in hosted.stored if p.startswith("pieces/")]


def test_a_private_link_opens_the_projects_elsewhere(hosted):
    first, second = visitor(hosted), visitor(hosted)
    file = ("shop.zip", zipped({"shop/a.py": "def one(): pass\n"}))
    first.post("/api/repos/upload", files={"file": file})
    key = first.get("/api/access").json()["key"]
    assert names(second) == []
    # A wrong or empty key leaves the browser with its own projects.
    before = second.get("/api/access").json()["key"]
    assert second.put("/api/access", json={"key": "x"}).status_code == 400
    assert second.put("/api/access", json={"key": "0" * 64}).status_code == 404
    assert second.get("/api/access").json()["key"] == before
    assert second.put("/api/access", json={"key": key}).status_code == 204
    assert names(second) == ["shop"]
    assert second.get("/api/access").json()["key"] == key


def test_a_large_map_is_sent_compressed(hosted):
    client = visitor(hosted)
    code = "".join(f"def f{i}():\n    return f{i + 1}()\n\n\n" for i in range(9_000))
    file = ("big.zip", zipped({"big/a.py": code}))
    key = client.post("/api/repos/upload", files={"file": file}).json()["repo"]
    with client.stream("GET", f"/api/repos/{key}/graph") as reply:
        sent = sum(len(b) for b in reply.iter_raw())
    assert reply.headers["content-encoding"] == "gzip"
    assert "content-length" not in reply.headers
    whole = len(client.get(f"/api/repos/{key}/graph").content)
    assert whole > 4_500_000 > sent


def test_versions_of_a_github_project(hosted, monkeypatch):
    old = {
        "shop/rules.py": "def check(n):\n    if n > 5:\n        raise ValueError('Too many')\n"
        "    return n\n\n\ndef unused(): pass\n",
        "shop/web.py": "from shop.rules import check\n\n\ndef buy(n):\n    return check(n)\n",
        "docs.md": "old words\n",
    }
    new = {
        **old,
        "shop/rules.py": old["shop/rules.py"].replace("n > 5", "n > 9"),
        "docs.md": "new words\n",
    }
    a, b = "a" * 40, "b" * 40
    row = "<entry><id>tag:github.com,2008:Grit::Commit/{}</id><title> Fix\n it </title><updated>2026-01-01T00:00:00Z</updated><author><name>Ann</name></author></entry>"
    pages = {
        "https://codeload.github.com/acme/shop/zip/HEAD": zipped(
            {"shop-main/" + k: v for k, v in new.items()}
        ),
        "https://codeload.github.com/acme/shop/zip/" + a: zipped(
            {"shop-a/" + k: v for k, v in old.items()}
        ),
        "https://codeload.github.com/acme/shop/zip/" + b: zipped(
            {"shop-b/" + k: v for k, v in new.items()}
        ),
        "https://github.com/acme/shop.git/info/refs?service=git-upload-pack": (
            f"001e# service=git-upload-pack\n0000015a{b} HEAD\0caps\n"
            f"003d{b} refs/heads/main\n003d{a} refs/heads/older\n"
            f"0040{'c' * 40} refs/tags/v1\n0043{a} refs/tags/v1^{{}}\n0000"
        ).encode(),
        "https://github.com/acme/shop/commits.atom": (
            '<feed xmlns="http://www.w3.org/2005/Atom">'
            + row.format(b)
            + row.format(a)
            + "</feed>"
        ).encode(),
    }

    class Reply:
        def __init__(self, url):
            self.status_code = 200 if url in pages else 404
            self.body = pages.get(url, b"")

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def iter_bytes(self):
            return iter([self.body])

    monkeypatch.setattr(hosted.httpx, "stream", lambda _, url, **k: Reply(url))
    client = visitor(hosted)
    key = client.post(
        "/api/repos", json={"url": "https://github.com/acme/shop"}
    ).json()["repo"]
    found = client.get("/api/git/compare/refs", params={"repo": key}).json()
    assert found["branches"] == ["main", "older"]
    assert [(c["sha"], c["message"]) for c in found["commits"]] == [
        (a, "Fix it"),
        (b, "Fix it"),
    ]
    for base in (a, "older", "v1"):
        body = {"repo": key, "base": base, "head": "main"}
        report = client.post("/api/report", json=body).json()
        assert [s["name"] for s in report["changed"]] == ["check"]
        assert "buy" in report["markdown"]
    wrong = client.post("/api/report", json={"repo": key, "base": "nowhere"})
    assert (wrong.status_code, wrong.json()["detail"]) == (400, "Unknown revision")
    gone = client.post("/api/report", json={"repo": key, "base": "d" * 40})
    assert gone.status_code == 400 and "Is the project public" in gone.json()["detail"]
    sides = client.get(
        "/api/git/compare", params={"repo": key, "base": a, "head": b}
    ).json()
    assert {c["label"] for c in sides["changes"] if c["kind"] == "node"} >= {
        "shop.rules.check"
    }
    frame = client.get(f"/api/git/snapshot/{a}", params={"repo": key}).json()
    assert "shop/rules.py" in frame["files"]
    # An uploaded ZIP has no versions to go back to.
    file = ("shop.zip", zipped(old))
    other = client.post("/api/repos/upload", files={"file": file}).json()["repo"]
    none = client.get("/api/git/compare/refs", params={"repo": other})
    assert none.status_code == 400 and "GitHub link" in none.json()["detail"]


def test_a_change_between_two_folders_reads_like_git(tmp_path):
    before = {
        "a.py": "one\ntwo\nthree\n",
        "gone.py": "x = 1\n",
        "old/place.py": "def f():\n    return 1\n\n\ndef g():\n    return 2\n",
        "same.py": "s\n",
    }
    after = {
        "a.py": "one\n2\nthree\nfour\n",
        "new.py": "y = 2\n\nz = 3\n",
        "new/place.py": "def f():\n    return 1\n\n\ndef g():\n    return 3\n",
        "same.py": "s\n",
    }
    for path, text in before.items():
        (tmp_path / path).parent.mkdir(exist_ok=True)
        (tmp_path / path).write_text(text)
    text = remote.patch(before, after)
    assert "rename from old/place.py\nrename to new/place.py" in text
    run = ["git", "apply", "--unidiff-zero", "-"]
    subprocess.run(run, cwd=tmp_path, input=text, text=True, check=True)
    left = {
        p.relative_to(tmp_path).as_posix(): p.read_text()
        for p in tmp_path.rglob("*.py")
    }
    assert left == after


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

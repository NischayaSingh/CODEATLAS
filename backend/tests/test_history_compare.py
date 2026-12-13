import subprocess

from fastapi.testclient import TestClient

from codeatlas.api import app
from codeatlas.indexing.engine import db, index


def test_compare_branch_snapshots(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    root.mkdir()
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root, text=True).strip()

    git("init", "-q")
    git("config", "user.name", "History Test")
    git("config", "user.email", "test@example.org")
    source = root / "service.py"
    source.write_text(
        "def old(): return 1\ndef same(): return 1\ndef run(): return old() + same()\n"
    )
    git("add", ".")
    git("commit", "-qm", "base")
    base = git("rev-parse", "HEAD")
    git("branch", "baseline")
    source.write_text(
        "def new(): return 1\ndef same(): return 2\ndef run(): return new() + same()\n"
    )
    git("commit", "-qam", "head")
    repo = index(root).id
    client = TestClient(app)

    def compare(left, right):
        return client.get(
            "/git/compare", params={"repo": repo, "base": left, "head": right}
        )

    assert (
        "baseline"
        in client.get("/git/compare/refs", params={"repo": repo}).json()["branches"]
    )
    result = compare("baseline", "HEAD").json()
    assert result["base"] == base
    for kind in ("node", "edge"):
        changes = [c for c in result["changes"] if c["kind"] == kind]
        assert {c["status"] for c in changes} == {"added", "removed", "changed"}
        for status in ("added", "removed", "changed"):
            assert sum(d[kind][status] for d in result["domains"].values()) == sum(
                c["status"] == status for c in changes
            )
    assert any(
        c["label"].endswith("same") and c["status"] == "changed"
        for c in result["changes"]
    )
    scores = [c["risk"] for c in result["changes"]]
    assert scores == sorted(scores, reverse=True) and scores[0] > 0
    assert compare(base, "baseline").json()["changes"] == []
    assert compare("missing-branch", "HEAD").status_code == 400
    with db() as conn:
        assert (
            conn.execute(
                "select count(*) from snapshots where repo=?", (repo,)
            ).fetchone()[0]
            == 2
        )


def test_code_that_only_moved_is_not_reported_as_changed(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    root.mkdir()
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))

    def git(*args):
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
            cwd=root,
            check=True,
            capture_output=True,
        )

    code = "def helper():\n    return 1\n\n\ndef run():\n    return helper()\n"
    git("init", "-q")
    (root / "service.py").write_text(code)
    git("add", ".")
    git("commit", "-qm", "base")
    (root / "service.py").write_text("def added():\n    return 2\n\n\n" + code)
    git("commit", "-qam", "head")
    repo = index(root).id

    result = TestClient(app).get(
        "/git/compare", params={"repo": repo, "base": "HEAD~1", "head": "HEAD"}
    )

    named = {
        (c["kind"], c["status"], c["label"])
        for c in result.json()["changes"]
        if ("helper" in c["label"] or "run" in c["label"] or "added" in c["label"])
        # The new function is rightly reported as part of its file.
        and "CONTAINS" not in c["label"]
    }
    assert named == {("node", "added", "service.added")}

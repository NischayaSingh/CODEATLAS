from codeatlas.indexing.engine import index
from codeatlas.indexing.store import load


def test_load_after_switching_databases(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    source = repo / "app.py"
    for name in ("first", "second"):
        monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / name))
        source.write_text(f"value = '{name}'\n")
        graph = index(repo)
        assert load(graph.id).sources["app.py"] == source.read_text()

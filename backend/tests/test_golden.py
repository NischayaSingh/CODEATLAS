from pathlib import Path

from codeatlas.cli import evaluate


def test_python_golden(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path))
    result = evaluate(Path(__file__).parent / "fixtures/py_golden")
    assert result["precision"] >= 0.95 and result["recall"] >= 0.85, result
    assert not result["missing_unresolved"]

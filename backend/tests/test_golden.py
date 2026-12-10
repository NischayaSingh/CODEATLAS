from pathlib import Path

from codeatlas.cli import evaluate


def test_python_golden(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path))
    result = evaluate(Path(__file__).parent / "fixtures/py_golden")
    assert result["precision"] >= 0.95 and result["recall"] >= 0.85, result
    assert not result["missing_unresolved"]


def test_cobol_golden(tmp_path, monkeypatch):
    from codeatlas.adapters.cobol import contract, normalize

    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path))
    result = evaluate(Path(__file__).parent / "fixtures/cobol_golden")
    assert (
        result["precision"] >= 0.95
        and result["recall"] >= 0.85
        and not result["missing_unresolved"]
    ), result
    assert normalize("000100* A comment\n000200 DISPLAY 'OK'.") == [
        ("DISPLAY 'OK'.", 2)
    ]
    assert (
        contract("       05 AMOUNT PIC S9(7)V99 COMP-3.")["properties"]["AMOUNT"][
            "x-scale"
        ]
        == 2
    )

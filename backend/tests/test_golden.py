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


def test_copybook_fields_and_cics(tmp_path, monkeypatch):
    from codeatlas.analysis.intel import impact
    from codeatlas.indexing.engine import index

    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "db"))
    (tmp_path / "AMTS.cpy").write_text("       05 BALANCE PIC 9(5).")
    (tmp_path / "APP.cbl").write_text(
        "       PROGRAM-ID. LEDGER.\n       COPY AMTS.\n       PROCEDURE DIVISION.\n       ADD-TXN.\n           MOVE 100 TO BALANCE."
    )
    (tmp_path / "APP.csd").write_text(
        " DEFINE TRANSACTION(POST) GROUP(TEST)\n PROGRAM(LEDGER)"
    )
    g = index(tmp_path)
    ids = {n.qualname: n.id for n in g.nodes.values()}
    assert ids["LEDGER.ADD-TXN"] in [
        a.id for a in impact(g, [ids["AMTS.BALANCE"]]).affected
    ]
    assert any(e.src == ids["POST"] and e.dst == ids["LEDGER"] for e in g.edges)

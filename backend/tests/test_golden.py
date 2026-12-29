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


def test_cobol_writes_reach_their_file(tmp_path, monkeypatch):
    """WRITE and REWRITE name a record, READ and DELETE the file itself."""
    from codeatlas.analysis.intel import impact
    from codeatlas.indexing.engine import index

    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "db"))
    root = tmp_path / "app"
    root.mkdir()
    lines = """PROGRAM-ID. POSTING.
DATA DIVISION.
FILE SECTION.
FD  ACCOUNTS.
01  ACCOUNT-REC.
    05 ACCOUNT-ID PIC 9(5).
FD  AUDIT.
    COPY AUDITREC.
WORKING-STORAGE SECTION.
01  WORK-REC PIC X(5).
PROCEDURE DIVISION.
MAIN-PARA.
    READ ACCOUNTS INTO WORK-REC
    PERFORM CHANGE-IT
    PERFORM NOTE-IT
    PERFORM DROP-IT.
CHANGE-IT.
    REWRITE ACCOUNT-REC FROM WORK-REC.
NOTE-IT.
    IF WORK-REC = SPACES CONTINUE ELSE WRITE AUDIT-REC END-IF.
DROP-IT.
    DELETE ACCOUNTS RECORD.
ODD-ONE.
    WRITE WORK-REC.
    DISPLAY 'WRITE ACCOUNT-REC'."""
    (root / "POSTING.cbl").write_text(
        "".join(f"       {line}\n" for line in lines.splitlines())
    )
    g = index(root)
    files = {i: n.name for i, n in g.nodes.items() if n.kind == "datafile"}
    found = {
        (g.nodes[e.src].name, e.kind, files[e.dst]) for e in g.edges if e.dst in files
    }
    assert found == {
        ("MAIN-PARA", "READS", "ACCOUNTS"),
        ("CHANGE-IT", "WRITES", "ACCOUNTS"),
        # Its record stands in a copybook, and it is the only such file.
        ("NOTE-IT", "WRITES", "AUDIT"),
        ("DROP-IT", "WRITES", "ACCOUNTS"),
    }
    change = next(i for i, n in g.nodes.items() if n.name == "CHANGE-IT")
    said = [r.text for r in impact(g, [change]).reasons]
    assert "It leads to a write to ACCOUNTS" in said

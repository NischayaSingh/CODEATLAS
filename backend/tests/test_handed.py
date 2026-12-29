"""Who gets the data that a COBOL program writes, though no program calls the other."""

import pytest

from codeatlas.analysis import drafts
from codeatlas.analysis.intel import impact, network
from codeatlas.indexing.engine import index

PROGRAM = """       IDENTIFICATION DIVISION.
       PROGRAM-ID. {name}.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT {file} ASSIGN TO {dd}.
       DATA DIVISION.
       FILE SECTION.
       FD {file}.
       COPY PAYREC.
       WORKING-STORAGE SECTION.
       01 WS-TOTAL PIC 9(5).
       PROCEDURE DIVISION.
       MAIN-PARA.
{rows}
           STOP RUN.
"""
JOB = """//DAILY JOB
//PAY EXEC PGM=PAYOUT
//OUTDD DD DSN=BANK.PAID,DISP=(NEW,CATLG)
//SORT EXEC PGM=SORT
//SORTIN DD DSN=BANK.PAID,DISP=SHR
//SORTOUT DD DSN=BANK.SORTED,DISP=(NEW,CATLG)
//SHOW EXEC PGM=LISTING
//INDD DD DSN=BANK.SORTED,DISP=SHR
//OTHER EXEC PGM=APART
//INDD DD DSN=BANK.OTHER,DISP=SHR
"""


@pytest.fixture
def bank(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))
    root = tmp_path / "bank"
    root.mkdir()

    def program(name, file, dd, *rows):
        text = "\n".join("           " + r for r in rows)
        made = PROGRAM.format(name=name, file=file, dd=dd, rows=text)
        (root / f"{name}.cbl").write_text(made)

    (root / "PAYREC.cpy").write_text(
        "       01 PAY-REC.\n           05 PAY PIC 9(5).\n"
    )
    pay = "WRITE PAY-REC."
    program("PAYOUT", "PAID-FILE", "OUTDD", "ADD 1 TO WS-TOTAL.", pay)
    program("LISTING", "SORTED-FILE", "INDD", "READ SORTED-FILE.", "DISPLAY PAY.")
    program("APART", "OTHER-FILE", "INDD", "READ OTHER-FILE.", "DISPLAY PAY.")
    (root / "DAILY.jcl").write_text(JOB)
    return index(root, persist=False)


def test_a_file_that_is_sorted_in_between_still_leads_to_its_reader(bank):
    found = network(bank).graph["handed"]
    # The two programs have other names for it, and only the job says it is the same.
    assert set(found.data["PAYOUT.cbl"]) == {"LISTING.cbl"}
    assert found.runs["PAYOUT.cbl"] == {"DAILY.jcl"}
    assert found.layouts["PAYREC.cpy"] == {"PAYOUT.cbl", "LISTING.cbl", "APART.cbl"}


def test_the_risk_of_a_program_counts_who_reads_its_data(bank):
    ids = {n.name: n.id for n in bank.nodes.values() if n.kind == "program"}
    writer, reader = (impact(bank, [ids[n]]) for n in ("PAYOUT", "LISTING"))
    assert writer.risk > reader.risk
    assert "1 other program reads what it writes" in writer.answers[0].why
    said = [r.text for r in writer.reasons]
    assert "1 other program reads the data it writes: LISTING" in said


def test_an_edit_lists_the_programs_that_read_the_data(bank):
    text = bank.sources["PAYOUT.cbl"].replace("ADD 1 TO", "ADD 2 TO")
    found = drafts.analyse(bank, [drafts.Draft(path="PAYOUT.cbl", text=text)])
    felt = {f.path: f.why for f in found.files}
    assert "LISTING.cbl" in felt and "APART.cbl" not in felt
    assert "reads BANK.SORTED, which PAYOUT.cbl writes" in felt["LISTING.cbl"]
    # Taking out the code that writes it is felt there as well.
    gone = bank.sources["PAYOUT.cbl"].split("       MAIN-PARA.")[0]
    found = drafts.analyse(bank, [drafts.Draft(path="PAYOUT.cbl", text=gone)])
    assert "LISTING.cbl" in {f.path for f in found.files}
    # A comment changes nothing for them.
    text = bank.sources["PAYOUT.cbl"] + "      * A NOTE\n"
    found = drafts.analyse(bank, [drafts.Draft(path="PAYOUT.cbl", text=text)])
    assert not found.files and found.risk.score == 0


def test_other_languages_do_not_have_it(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))
    (tmp_path / "a.py").write_text("def one():\n    return 1\n")
    found = network(index(tmp_path, persist=False)).graph["handed"]
    assert not any(found)

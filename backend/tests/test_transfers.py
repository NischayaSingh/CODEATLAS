"""COBOL programs that start another one whose name is in a variable."""

import textwrap

from codeatlas.indexing.engine import index

HEAD = """\
       IDENTIFICATION DIVISION.
       PROGRAM-ID. {name}.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
{data}
       PROCEDURE DIVISION.
{code}
"""


def program(root, name, code, data=""):
    def lines(text):
        return textwrap.indent(textwrap.dedent(text).strip("\n"), " " * 7)

    text = HEAD.format(name=name, data=lines(data), code=lines(code))
    (root / f"{name}.cbl").write_text(text)


def transfers(graph, name):
    return {
        graph.nodes[e.dst].name: e
        for e in graph.edges
        if e.kind == "CALLS_PROGRAM" and f"/{name}.cbl" in "/" + e.evidence[0].path
    }


def test_the_name_moved_into_the_variable_is_the_program(tmp_path):
    program(tmp_path, "MENU", "MAIN-PARA.\n    GOBACK.")
    program(
        tmp_path,
        "SCREEN",
        """
        MAIN-PARA.
            MOVE 'MENU' TO WS-NEXT
            EXEC CICS XCTL PROGRAM(WS-NEXT) END-EXEC.
        """,
        "01 WS-NEXT PIC X(8).",
    )
    graph = index(tmp_path, persist=False)
    found = transfers(graph, "SCREEN")
    assert list(found) == ["MENU"]
    # The transfer, and the line that put the name there.
    assert len(found["MENU"].evidence) == 2
    assert "MOVE 'MENU'" in found["MENU"].evidence[1].snippet


def test_a_variable_that_is_not_known_is_not_called_a_program(tmp_path):
    program(
        tmp_path,
        "SCREEN",
        """
        MAIN-PARA.
            EXEC CICS XCTL PROGRAM(LK-NEXT) END-EXEC.
        """,
        "01 LK-NEXT PIC X(8).",
    )
    found = transfers(index(tmp_path, persist=False), "SCREEN")
    assert list(found) == ["LK-NEXT (a variable)"]


def test_words_in_a_message_are_not_a_call(tmp_path):
    program(
        tmp_path,
        "SCREEN",
        """
        MAIN-PARA.
            DISPLAY 'CALL FAILED'
            GOBACK.
        """,
        "01 WS-NEXT PIC X(8).",
    )
    assert not transfers(index(tmp_path, persist=False), "SCREEN")

from pathlib import Path

import pytest

from codeatlas.assistant import recipes
from codeatlas.cli import evaluate
from codeatlas.indexing.engine import index
from codeatlas.views.business import business
from codeatlas.views.flow import cfg

ROOT = Path(__file__).parents[2]


@pytest.mark.parametrize(
    "language", ["java_golden", "fortran_golden", "ts_golden", "sol_golden"]
)
def test_golden(language, tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path))
    result = evaluate(Path(__file__).parent / "fixtures" / language)
    assert result["precision"] >= 0.95 and result["recall"] >= 0.9, result
    assert not result["missing_unresolved"]


@pytest.mark.parametrize(
    "sample,start,expected",
    [
        (
            "transactions",
            "POST /transactions",
            ["amount <= 0?", "Reject: Amount must be positive", "Save to TRANSACTIONS"],
        ),
        (
            "banking-java",
            "POST /api/transfers",
            [
                "Reject: Amount must be positive",
                "Save to AUDIT_LOG",
                "Save to ACCOUNTS",
            ],
        ),
        (
            "fortran-payroll",
            "payroll",
            ["Reject: No employees to pay", "Save to PAYSLIPS.DAT", "taxable <= 0.0?"],
        ),
    ],
)
def test_business_process(sample, start, expected, tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path))
    g = index(ROOT / "demo" / sample, persist=False)
    node = next(n for n in g.nodes.values() if n.qualname == start)
    chart = business(g, node.id)
    labels = [s.label for s in chart.stops]
    assert not set(expected) - set(labels), labels
    assert labels[-1] in {"Send response", "Finished"}
    ids = {s.id for s in chart.stops}
    assert all(r.src in ids and r.dst in ids for r in chart.roads)
    # A rejection ends the process.
    rejected = {s.id for s in chart.stops if s.kind == "reject"}
    assert not rejected & {r.src for r in chart.roads}


def test_statement_flow_java_fortran_cobol(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "db"))
    (tmp_path / "A.java").write_text(
        "public class A {\n  int run(int x) {\n    int y = 0;\n"
        "    for (int i = 0; i < x; i++) {\n      if (i > 2) { break; }\n      y += i;\n    }\n"
        '    try { y++; } catch (Exception e) { return -1; }\n    return y; // } "{"\n  }\n}\n'
    )
    (tmp_path / "s.f90").write_text(
        "subroutine s(x)\n  integer x, i\n  do i = 1, x\n    if (i > 2) exit\n  end do\n"
        "  select case (x)\n  case (1)\n    x = 2\n  case default\n    x = 3\n  end select\nend subroutine\n"
    )
    (tmp_path / "P.cbl").write_text(
        "       PROGRAM-ID. P.\n       PROCEDURE DIVISION.\n       MAIN.\n"
        "           IF A > 1\n              MOVE 1 TO B\n           ELSE\n"
        "              MOVE 2 TO B\n           END-IF\n           GOBACK.\n"
    )
    g = index(tmp_path)
    kinds = {}
    for name in ["A.run", "s", "P.MAIN"]:
        node = next(n for n in g.nodes.values() if n.qualname == name)
        chart = cfg(g, node.id)
        kinds[name] = {s.kind for s in chart.stops}
        assert chart.roads
    assert {"For", "If", "Try", "Return"} <= kinds["A.run"]
    assert {"Do", "If", "Switch"} <= kinds["s"]
    assert {"IF", "MOVE", "GOBACK"} <= kinds["P.MAIN"]


def test_package_root_imports(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "db"))
    package = tmp_path / "shop"
    (package / "core").mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (package / "core" / "__init__.py").write_text("from .money import total\n")
    (package / "core" / "money.py").write_text("def total():\n    return 1\n")
    (package / "app.py").write_text(
        "from shop.core import total\n\ndef run():\n    print(len([]))\n    return total()\n"
    )
    g = index(package)
    calls = {
        (g.nodes[e.src].name, g.nodes[e.dst].qualname, e.resolution)
        for e in g.edges
        if e.kind == "CALLS"
    }
    assert calls == {("run", "core.money.total", "exact")}


def test_layered_architecture(tmp_path, monkeypatch):
    from codeatlas.views.architecture import architecture

    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "db"))
    g = index(ROOT / "demo" / "banking-java", persist=False)
    model = architecture(g)
    tier = {c.label: c.tier for c in model.components}
    assert tier["POST /api/transfers"] == "entry"
    assert tier["TransferController.java"] == "interface"
    assert tier["TransferService.java"] == "service"
    assert tier["AuditLog.java"] == "data"
    assert tier["ACCOUNTS"] == "stores"
    assert tier["org.springframework"] == "external"
    service = next(c for c in model.components if c.label == "TransferService.java")
    assert service.symbols == len(
        [
            n
            for n in g.nodes.values()
            if n.path == service.paths[0] and n.kind in {"class", "method"}
        ]
    )
    ids = {c.id for c in model.components}
    assert all(x.src in ids and x.dst in ids for x in model.links)
    inside = architecture(g, focus=service.id)
    assert [t.id for t in inside.tiers] == ["callers", "inside", "callees"]
    assert {c.label for c in inside.components if c.tier == "inside"} >= {
        "transfer",
        "calculateFee",
    }
    assert architecture(g, level="overview").components


def test_refusals_and_offline_rules(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path))
    g = index("demo/banking-java")
    lines, ids, _, _ = recipes.answer(g, "What are the business rules?", "")
    text = "\n".join(lines)
    assert "Amount must be positive" in text
    assert "Reject: Declined" in text
    assert "Hold for Review" in text
    assert ids
    # Constructors are called by the language, so they are not dead code.
    assert not [n for n in g.nodes.values() if n.is_dead and n.kind == "method"]

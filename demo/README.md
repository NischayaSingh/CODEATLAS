# Sample projects

Small code bases written to show and test the analyzer. Index them with `make demo`.

| Folder | Language | What it is |
| --- | --- | --- |
| [banking-java](banking-java) | Java (Spring) | A money-transfer service |
| [fortran-payroll](fortran-payroll) | FORTRAN | A payroll run |
| [transactions](transactions) | Python (FastAPI) | Payments saved to SQLite |

`make demo` indexes `banking-java` from a copy with a sample Git history (five commits, written by `scripts/demo_history.py` into `history/`), so the History screens have something to compare. The history is sample data, not a record of this project.

`make demo` also downloads public projects (Flask, AWS CardDemo, Django, Healthchecks) into this folder. Git ignores them.

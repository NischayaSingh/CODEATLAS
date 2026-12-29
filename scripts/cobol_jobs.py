"""Runs the batch jobs of CardDemo, a mainframe credit card system, on this computer.

CardDemo is published by AWS under the Apache License 2.0. Its online screens need a
mainframe. Its batch programs only read and write files, so GnuCOBOL can run them. Here
they run one after the other like at the end of a day in a bank: post the payments of the
day, work out the interest, print the report and the statements, export the customers.

scripts/cobol_accuracy.py plants mistakes and looks which jobs come out different. All of
it happens on a copy in a folder of its own.
"""

import os
import re
import shutil
import subprocess
from pathlib import Path

# The clock of every run. The jobs write it into their files.
NOW = "2022/06/11 10:00:00.00"
BATCH = [
    "CBACT01C",
    "CBACT02C",
    "CBACT03C",
    "CBACT04C",
    "CBCUS01C",
    "CBEXPORT",
    "CBIMPORT",
    "CBSTM03A",
    "CBSTM03B",
    "CBTRN01C",
    "CBTRN02C",
    "CBTRN03C",
]
# A file with keys: length of a record, start and length of the key, and a second key.
KEYED = {
    "ACCT": (300, 1, 11, None),
    "CARD": (150, 1, 16, None),
    "CUST": (500, 1, 9, None),
    "XREF": (50, 1, 16, (26, 11)),
    "DISC": (50, 1, 16, None),
    "TCAT": (50, 1, 17, None),
    "TYPE": (60, 1, 2, None),
    "CATG": (60, 1, 6, None),
    "TRAN": (350, 1, 16, None),
    "TRXF": (350, 1, 32, None),
    "EXPO": (500, 28, 4, None),
}
DATA = {
    "ACCT": "acctdata",
    "CARD": "carddata",
    "CUST": "custdata",
    "XREF": "cardxref",
    "DISC": "discgrp",
    "TCAT": "tcatbal",
    "TYPE": "trantype",
    "CATG": "trancatg",
}
# The jobs in the order in which they run, each with its program, the name that the
# program has for each file, what it writes in sequence and which keyed files it changes.
JOBS = (
    ("CHECKTRN", "CBTRN01C", "DALYTRAN=daily CUSTFILE=CUST XREFFILE=XREF CARDFILE=CARD ACCTFILE=ACCT TRANFILE=TRAN", "", ""),
    ("POSTTRAN", "CBTRN02C", "DALYTRAN=daily TRANFILE=TRAN XREFFILE=XREF ACCTFILE=ACCT TCATBALF=TCAT", "DALYREJS", "ACCT TCAT TRAN"),
    ("INTCALC", "CBACT04C", "TCATBALF=TCAT XREFFILE=XREF ACCTFILE=ACCT DISCGRP=DISC", "TRANSACT", "ACCT"),
    ("COMBTRAN", "", "", "", ""),
    ("TRANREPT", "CBTRN03C", "TRANFILE=sorted CARDXREF=XREF TRANTYPE=TYPE TRANCATG=CATG DATEPARM=dates", "TRANREPT", ""),
    ("CREASTMT", "CBSTM03A", "TRNXFILE=TRXF XREFFILE=XREF ACCTFILE=ACCT CUSTFILE=CUST", "STMTFILE HTMLFILE", ""),
    ("READACCT", "CBACT01C", "ACCTFILE=ACCT", "OUTFILE ARRYFILE VBRCFILE", ""),
    ("READCARD", "CBACT02C", "CARDFILE=CARD", "", ""),
    ("READXREF", "CBACT03C", "XREFFILE=XREF", "", ""),
    ("READCUST", "CBCUS01C", "CUSTFILE=CUST", "", ""),
    ("CBEXPORT", "CBEXPORT", "CUSTFILE=CUST ACCTFILE=ACCT XREFFILE=XREF TRANSACT=TRAN CARDFILE=CARD EXPFILE=EXPO", "", "EXPO"),
    ("CBIMPORT", "CBIMPORT", "EXPFILE=EXPO", "CUSTOUT ACCTOUT XREFOUT TRNXOUT CARDOUT ERROUT", ""),
)  # fmt: skip

# What a mainframe offers and this computer does not: ending with an error, a date
# routine in assembler, and starting a program with a value from its job.
STANDS_IN = {
    "CEE3ABD": """       IDENTIFICATION DIVISION.
       PROGRAM-ID. CEE3ABD.
       PROCEDURE DIVISION.
           DISPLAY 'ABEND'.
           MOVE 12 TO RETURN-CODE.
           STOP RUN.
""",
    "COBDATFT": """       IDENTIFICATION DIVISION.
       PROGRAM-ID. COBDATFT.
       DATA DIVISION.
       LINKAGE SECTION.
           COPY CODATECN.
       PROCEDURE DIVISION USING CODATECN-REC.
           MOVE SPACES TO CODATECN-0UT-DATE.
           IF YYYY-MM-DD-IN
               STRING CODATECN-INP-DATE(1:4) CODATECN-INP-DATE(6:2)
                      CODATECN-INP-DATE(9:2) DELIMITED BY SIZE
                      INTO CODATECN-0UT-DATE
           ELSE
               STRING CODATECN-INP-DATE(1:4) '-'
                      CODATECN-INP-DATE(5:2) '-'
                      CODATECN-INP-DATE(7:2) DELIMITED BY SIZE
                      INTO CODATECN-0UT-DATE
           END-IF.
           GOBACK.
""",
    "RUNINT": """       IDENTIFICATION DIVISION.
       PROGRAM-ID. RUNINT.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  PARMS.
           05  PARM-LENGTH  PIC S9(04) COMP VALUE 10.
           05  PARM-DATE    PIC X(10) VALUE '2022071800'.
       PROCEDURE DIVISION.
           CALL 'CBACT04C' USING PARMS.
           STOP RUN.
""",
}


def copier(name, layout, load):
    """A program that fills a keyed file from a plain one, or the other way round."""
    size, first, long, second = layout
    parts = [(first, long, "K1")] + ([(*second, "K2")] if second else [])
    fields, at = [], 1
    for start, n, key in sorted(parts):
        if start > at:
            fields.append(f"           05  FILLER PIC X({start - at}).")
        fields.append(f"           05  {key} PIC X({n}).")
        at = start + n
    if size >= at:
        fields.append(f"           05  FILLER PIC X({size - at + 1}).")
    more = (
        "\n               ALTERNATE RECORD KEY IS K2 WITH DUPLICATES" if second else ""
    )
    source, target = ("PLAIN", "KEYED") if load else ("KEYED", "PLAIN")
    record = {"PLAIN": "PLAIN-REC", "KEYED": "KEYED-REC"}
    return f"""       IDENTIFICATION DIVISION.
       PROGRAM-ID. {name}.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT PLAIN ASSIGN TO PLAIN ORGANIZATION IS SEQUENTIAL.
           SELECT KEYED ASSIGN TO KEYED ORGANIZATION IS INDEXED
               ACCESS MODE IS SEQUENTIAL RECORD KEY IS K1{more}.
       DATA DIVISION.
       FILE SECTION.
       FD  PLAIN.
       01  PLAIN-REC PIC X({size}).
       FD  KEYED.
       01  KEYED-REC.
{chr(10).join(fields)}
       WORKING-STORAGE SECTION.
       01  DONE PIC X VALUE 'N'.
       PROCEDURE DIVISION.
           OPEN INPUT {source} OUTPUT {target}.
           PERFORM UNTIL DONE = 'Y'
               READ {source} NEXT RECORD AT END MOVE 'Y' TO DONE
               NOT AT END
                   MOVE {record[source]} TO {record[target]}
                   WRITE {record[target]}
               END-READ
           END-PERFORM.
           CLOSE PLAIN KEYED.
           STOP RUN.
"""


class Endless(RuntimeError):
    """A program that had to be stopped."""


COMPILE = ("cobc", "-m", "-std=ibm", "-fsign=EBCDIC", "-fassign-clause=external", "-w")


def compiled(program, source, folder, copies, *more):
    """Compiles a program. Says what is wrong with it, if anything."""
    path = Path(folder) / f"{program}.cbl"
    path.write_text(source)
    done = subprocess.run(
        [*COMPILE, *more, "-I", str(copies), path.name],
        cwd=folder,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    return done.stderr[-600:] if done.returncode else ""


def runnable(program, source):
    """The source of a program without the part that only a mainframe has.

    CBSTM03A begins by looking up the name of its job in the memory of z/OS. The two
    that export name a key outside of the file's record, which GnuCOBOL does not take.
    Every line keeps its number.
    """
    if program == "CBSTM03A":
        first = source.index("           SET ADDRESS OF PSA-BLOCK")
        last = source.index("           OPEN OUTPUT STMT-FILE HTML-FILE")
        source = source[:first] + "\n" * source[first:last].count("\n") + source[last:]
    source = source.replace(
        "RECORD KEY IS EXPORT-SEQUENCE-NUM", "RECORD KEY IS EXPORT-FILE-KEY"
    )
    return re.sub(
        r"( +01  EXPORT-(?:OUTPUT|INPUT)-RECORD) +PIC X\(500\)\.\s*\n\s*\n",
        r"\1. 05 FILLER PIC X(27).\n"
        "           05 EXPORT-FILE-KEY PIC X(4). 05 FILLER PIC X(469).\n",
        source,
    )


def build(app, folder, *more):
    """Compiles everything into a folder and fills the files with the data of CardDemo."""
    app, folder = Path(app), Path(folder)
    for name in ("bin", "cpy", "data"):
        (folder / name).mkdir(parents=True, exist_ok=True)
    for p in (app / "cpy").iterdir():
        # Tabs push a line out of the columns that COBOL reads.
        text = "\n".join(
            " " * 11 + r.strip() if "\t" in r else r for r in p.read_text().split("\n")
        )
        (folder / "cpy" / f"{p.stem.upper()}.cpy").write_text(text)
    wrong = {}
    for name, text in STANDS_IN.items():
        wrong[name] = compiled(name, text, folder / "bin", folder / "cpy")
    for name, layout in KEYED.items():
        for way in ("L", "U"):
            text = copier(way + name, layout, way == "L")
            wrong[way + name] = compiled(
                way + name, text, folder / "bin", folder / "cpy"
            )
    for name in BATCH:
        text = runnable(name, original(app, name))
        wrong[name] = compiled(name, text, folder / "bin", folder / "cpy", *more)
    if any(wrong.values()):
        raise SystemExit("\n".join(f"{k}: {v}" for k, v in wrong.items() if v))
    data = folder / "data"
    for name, plain in DATA.items():
        rows = (app / "data/ASCII" / f"{plain}.txt").read_text().splitlines()
        plain = data / f"{name}.plain"
        plain.write_text(
            "".join(r[: KEYED[name][0]].ljust(KEYED[name][0]) for r in rows)
        )
        copy(folder / "bin", data, name, "L")
    rows = (app / "data/ASCII/dailytran.txt").read_text().splitlines()
    (data / "daily").write_text("".join(r[:350].ljust(350) for r in rows))
    (data / "dates").write_text("2022-01-01 2022-07-06".ljust(80))
    (data / "TRAN.plain").write_text("")
    copy(folder / "bin", data, "TRAN", "L")


def original(app, program):
    found = next(p for p in (Path(app) / "cbl").iterdir() if p.stem == program)
    return found.read_text()


def start(program, binaries, files, seconds, **more):
    # cobcrun finds a program in the first folder of the path that has it, which is how
    # one with a mistake takes the place of the original.
    env = {
        "PATH": os.environ["PATH"],
        "COB_LIBRARY_PATH": os.pathsep.join(map(str, binaries)),
        "COB_CURRENT_DATE": NOW,
        **{f"DD_{k}": str(v) for k, v in files.items()},
        **more,
    }
    # A mistake can make a program write without end, so there is a limit for both.
    ask = f"ulimit -f 40000; ulimit -t {seconds}; exec cobcrun {program}"
    done = subprocess.run(
        ["/bin/sh", "-c", ask], env=env, capture_output=True, check=False
    )
    if done.returncode < 0:
        raise Endless(program)
    return done


def copy(binaries, data, name, way):
    """Fills a keyed file from a plain one (L), or writes it out in order (U)."""
    files = {"PLAIN": data / f"{name}.plain", "KEYED": data / name}
    if way == "L":
        for old in data.glob(f"{name}*"):
            if old.name == name or re.fullmatch(rf"{name}\.\d+", old.name):
                old.unlink()
    done = start(way + name, [binaries], files, 60)
    if done.returncode and way == "U":
        # A program with a mistake left a file that nobody can read any more.
        files["PLAIN"].write_bytes(b"")


def rows(path, size):
    text = path.read_bytes() if path.exists() else b""
    return [text[i : i + size] for i in range(0, len(text), size)]


def combine(binaries, data):
    """What the SORT and IDCAMS steps between the programs do."""
    copy(binaries, data, "TRAN", "U")
    everything = rows(data / "TRAN.plain", 350) + rows(data / "TRANSACT", 350)
    everything = [r for r in everything if len(r) == 350]
    known = {r[:16]: r for r in sorted(everything, reverse=True)}
    (data / "TRAN.plain").write_bytes(b"".join(known[k] for k in sorted(known)))
    copy(binaries, data, "TRAN", "L")
    daily = [r for r in known.values() if b"2022-01-01" <= r[304:314] <= b"2022-07-06"]
    (data / "sorted").write_bytes(
        b"".join(sorted(daily, key=lambda r: (r[262:278], r)))
    )
    turned = [r[262:278] + r[:262] + r[278:328] + b" " * 22 for r in known.values()]
    turned = {r[:32]: r for r in turned}
    (data / "TRXF.plain").write_bytes(b"".join(turned[k] for k in sorted(turned)))
    copy(binaries, data, "TRXF", "L")


def a_day(folder, data, changed=None, first="", seconds=10, keep=False, **more):
    """Runs the jobs on a copy of the data. Gives what came out of each.

    With `first` it begins at that job, with the files as they were then. For that,
    `keep` puts a copy of them aside before each job.
    """
    folder, data = Path(folder), Path(data)
    shutil.copytree(folder / "before" / first if first else folder / "data", data)
    own = folder / "bin"
    binaries = [*([changed] if changed else []), own]
    came, on = {}, not first
    for job, program, files, written, touched in JOBS:
        on = on or job == first
        if not on:
            continue
        if keep:
            shutil.copytree(data, folder / "before" / job)
        if not program:
            combine(own, data)
            continue
        places = dict(f.split("=") for f in files.split()) | {
            w: w for w in written.split()
        }
        done = start(
            "RUNINT" if program == "CBACT04C" else program,
            binaries,
            {k: data / v for k, v in places.items()},
            seconds,
            **{k: v.format(job=job) for k, v in more.items()},
        )
        out = [str(done.returncode).encode(), done.stdout]
        out += [
            (data / w).read_bytes() if (data / w).exists() else b""
            for w in written.split()
        ]
        for name in touched.split():
            copy(own, data, name, "U")
            out.append((data / f"{name}.plain").read_bytes())
        came[job] = b"\0".join(out)
    return came

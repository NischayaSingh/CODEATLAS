"""Who gets the data that a COBOL program writes.

Batch programs seldom call each other. One writes a file, and the next one reads it, so
that is the way a mistake goes on. Each program has a name of its own for the file: the
same accounts are ACCOUNT-FILE in one and ACCTFILE-FILE in another. Which file it really
is stands in the job that runs the program, in JCL, or in the CICS definitions:

    SELECT ACCOUNT-FILE ASSIGN TO ACCTFILE          in the program
    //ACCTFILE DD DSN=BANK.ACCOUNTS                 in the job
    DEFINE FILE(ACCTDAT) ... DSNAME(BANK.ACCOUNTS)  for the screens

Steps that only sort or copy a file hand its data on as well.
"""

import re
from collections import defaultdict
from typing import NamedTuple

SELECT = re.compile(
    r"\bSELECT\s+(?:OPTIONAL\s+)?([\w-]+)\s+ASSIGN\s+(?:TO\s+)?['\"]?([\w-]+)", re.I
)
DEFINED = re.compile(
    r"\bDEFINE\s+FILE\(([\w@#$]+)\)(.*?)(?=\bDEFINE\s|\Z)", re.I | re.S
)
DATASET = re.compile(r"\bDSN(?:AME)?[=(]([\w.@#$&-]+)", re.I)
CARD = re.compile(r"^//(\S*)\s+(EXEC|DD)\s*(.*)$", re.I)
PROGRAM = re.compile(r"\bPGM=([\w@#$]+)", re.I)
REPRO = re.compile(r"\bREPRO\b.*?\bOUTFILE\(\s*([\w@#$]+)", re.I | re.S)
CALLED = re.compile(r"(?<![\w-])(?:CALL\s+['\"\w]|LINK(?![\w-]))", re.I)
OUTPUTS = {"SORTOUT", "SYSUT2", "OUTFILE", "FILEOUT"}


def dd_of(name):
    """The name that a job has for a file, without what may stand before it: UT-S-PAY."""
    return name.upper().rpartition("-")[2]


def code_of(text):
    """The code of a COBOL source, without comments and the columns beside it."""
    return "\n".join(
        r[7:72] if len(r) > 6 and r[:6].strip().isalnum() or r[:7].isspace() else r[:72]
        for r in text.splitlines()
        if r[6:7] not in ("*", "/")
    )


def steps_of(text):
    """The steps of a job: the program, and the data set and use of each DD name."""
    found, step, name, held = [], None, "", []
    for row in text.splitlines():
        if row.startswith("//*"):
            continue
        card = CARD.match(row[:72])
        if card and card[2].upper() == "EXEC":
            pgm = PROGRAM.search(card[3])
            step = {"program": pgm[1].upper() if pgm else "", "files": {}, "text": ""}
            found.append(step)
            name = ""
        elif card and step is not None:
            # A card without a name goes on with the one before.
            name = (card[1].rpartition(".")[2] or name).upper()
            held = step["files"].setdefault(name, [])
            held.append(card[3])
        elif step is not None and row.startswith("//") and name:
            step["files"][name].append(row[2:72])
        elif step is not None:
            step["text"] += row[:72] + "\n"
    for step in found:
        copied = {n.upper() for n in REPRO.findall(step["text"])}
        for dd, cards in step["files"].items():
            whole = " ".join(cards)
            step["files"][dd] = (
                {n.upper().strip(".") for n in DATASET.findall(whole)},
                dd in OUTPUTS
                or dd in copied
                or bool(re.search(r"\bDISP=\(?(?:NEW|MOD)\b", whole, re.I)),
            )
    return found


def comes_back(g, e):
    """Whether a program goes on with the result of another one.

    With CALL and LINK it does. A menu that leaves for a screen with XCTL does not."""
    if not e.evidence:
        return False
    at = e.evidence[0]
    rows = g.sources.get(at.path, "").splitlines()[at.line - 1 : at.line + 2]
    return bool(CALLED.search(" ".join(rows)))


class Handed(NamedTuple):
    """The other files that a mistake in a COBOL file gets to, by its path."""

    # Jobs, screens and programs that run it and go on with what it leaves behind.
    runs: dict
    # Programs that read what it writes, each with the file and the link that reads it.
    data: dict
    # Programs whose records it lays out.
    layouts: dict

    def of(self, paths):
        return [{p for path in paths for p in by.get(path, ())} for by in self]

    def also(self, old):
        """With what an earlier version had, for an edit that takes such a link out."""
        return Handed(
            *(
                {
                    k: b[k] | a[k] if k in a and k in b else a.get(k, b.get(k))
                    for k in a.keys() | b.keys()
                }
                for a, b in zip(self, old, strict=True)
            )
        )


def handed(g):
    programs = {
        n.name.upper(): n.path
        for n in g.nodes.values()
        if n.kind == "program" and n.lang == "cbl"
    }
    if not programs:
        return Handed({}, {}, {})
    names, screens, runs, copies = {}, {}, defaultdict(list), defaultdict(set)
    callers = defaultdict(set)
    for path, text in g.sources.items():
        kind = path.rpartition(".")[2].lower()
        if kind in ("cbl", "cob"):
            names[path] = {
                a.upper(): dd_of(b) for a, b in SELECT.findall(code_of(text))
            }
        elif kind == "csd":
            for name, rest in DEFINED.findall(text):
                if at := DATASET.search(rest):
                    screens[name.upper()] = {at[1].upper()}
        elif kind in ("jcl", "prc", "proc"):
            for step in steps_of(text):
                if step["program"] in programs:
                    runs[programs[step["program"]]].append(step["files"])
                    callers[programs[step["program"]]].add(path)
                    continue
                # It sorts or copies: what goes in comes out again.
                into = {
                    d for sets, out in step["files"].values() if not out for d in sets
                }
                onto = {d for sets, out in step["files"].values() if out for d in sets}
                for d in into:
                    copies[d] |= onto
    # A program that another one calls uses the files of the job that runs the caller.
    for e in g.edges:
        a, b = g.nodes[e.src].path, g.nodes[e.dst].path
        if e.kind == "CALLS_PROGRAM" and b in names and b not in runs and a in runs:
            runs[b] = runs[a]

    def real(path, name):
        """The files behind the name that a program has for one."""
        own = names.get(path, {}).get(name.upper())
        if own:
            return {
                d for files in runs.get(path, ()) for d in files.get(own, ((), 0))[0]
            }
        return screens.get(name.upper(), set())

    writes, reads, layouts = defaultdict(set), defaultdict(dict), defaultdict(set)
    for e in g.edges:
        source, target = g.nodes[e.src], g.nodes[e.dst]
        if target.kind == "program" and source.path != target.path:
            if e.kind == "EXECUTES" or comes_back(g, e):
                callers[target.path].add(source.path)
        elif e.kind == "COPIES" and target.path:
            layouts[target.path].add(source.path)
        elif target.kind == "datafile" and e.kind == "WRITES":
            writes[source.path] |= real(source.path, target.name)
        elif target.kind == "datafile" and e.kind == "READS" and e.evidence:
            for d in real(source.path, target.name):
                reads[d].setdefault(source.path, e)
    data = {}
    for path, sets in writes.items():
        seen, left = set(sets), list(sets)
        while left:
            for d in copies.get(left.pop(), set()) - seen:
                seen.add(d)
                left.append(d)
        found = data[path] = {}
        # What it writes itself comes before the copies that are made of it.
        for d in [*sorted(sets), *sorted(seen - sets)]:
            for p, e in reads.get(d, {}).items():
                if p != path:
                    found.setdefault(p, (d, e))
    return Handed(dict(callers), data, dict(layouts))

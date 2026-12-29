import re
from pathlib import Path

from ..models import symbol
from .sql import table_access
from .transfers import Moves, started, tables


def normalize(source):
    result = []
    for i, raw in enumerate(source.splitlines(), 1):
        if re.fullmatch(r"[\d ]{1,6}", raw):
            continue  # a line with nothing but its number
        fixed = len(raw) > 6 and not raw[:6].strip(" 0123456789") and raw[6] in " */-Dd"
        if fixed and raw[6] in "*/Dd":
            continue
        code = (raw[7:72] if fixed else raw).split("*>", 1)[0].strip().upper()
        if fixed and raw[6] == "-" and result:
            old, line = result[-1]
            result[-1] = (old + " " + code, line)
        elif code.strip("*"):
            result.append((code, i))
    return result


# Lines for the listing, which carry no full stop.
DIRECTIVES = {"EJECT", "SKIP1", "SKIP2", "SKIP3"}


def unquoted(code):
    """The code without its texts, except the names of programs and copybooks.

    A message such as 'CALL FAILED' starts no program.
    """
    return re.sub(
        r"((?<![\w-])(?:CALL|COPY)\s+)?(?:'[^']*'|\"[^\"]*\")",
        lambda m: m[0] if m[1] else "''",
        code,
    )


def parse(item):
    path, source = item
    suffix = Path(path).suffix.lower()
    lines = normalize(source)
    end = max(1, len(source.splitlines()))
    program = Path(path).stem.upper()
    match = re.search(r"PROGRAM-ID\.\s*([\w-]+)", " ".join(x for x, _ in lines))
    if match:
        program = match[1]
    kind = (
        "copybook"
        if suffix in {".cpy", ".copy"}
        else "jcl_job"
        if suffix in {".jcl", ".proc"}
        else "program"
    )
    if kind == "jcl_job":
        job = re.search(r"^//([\w-]+)\s+JOB\b", source, re.M | re.I)
        if job:
            program = job[1].upper()
    root = symbol(
        kind, "cbl", path, program, end_line=end, is_entry_point=kind == "jcl_job"
    )
    root.metrics.sloc = len(lines)
    symbols = [root]
    refs = []
    scope = root
    proc = False
    values = {}
    declared = ""
    fields = set()
    transfers = []
    # Files by the names that statements use: READ and DELETE name the file itself,
    # WRITE and REWRITE one of its records.
    files = {}
    described = ""  # the file whose records are being declared
    bare = set()  # files whose records stand in a copybook
    changes = []
    sql = ""
    sql_line = 0
    ended = True  # whether the sentence before is finished
    for code, line in lines:

        def ref(kind, target, at=line, owner=scope):
            refs.append([owner.qualname, kind, target, at])

        def child(kind, name):
            return symbol(
                kind,
                "cbl",
                path,
                program + "." + name,
                parent_id=root.id,
                start_line=line,
                end_line=end,
            )

        if kind == "jcl_job":
            step = re.match(r"//([\w-]+)\s+EXEC\s+PGM=([\w-]+)", code)
            if step:
                scope = child("jcl_step", step[1])
                symbols.append(scope)
                ref("EXECUTES", step[2], owner=scope)
            ds = re.search(r"\bDSN=([\w.-]+)", code)
            if ds:
                ref("WRITES" if "DISP=(NEW" in code else "READS", "file:" + ds[1])
            continue
        if kind == "copybook":
            field = re.match(
                r"(?:0[1-9]|[1-4][0-9]|77)\s+([A-Z0-9-]+)\s+.*?\bPIC(?:TURE)?\s+", code
            )
            if field and field[1] != "FILLER":
                n = child("field", field[1])
                n.end_line = line
                symbols.append(n)
        proc |= "PROCEDURE DIVISION" in code
        item = re.match(r"\d+\s+([\w-]+)", code)
        if item and not proc:
            declared = item[1]
            fields.add(declared)
        # The VALUE clause is often on the line after the data name.
        literal = re.search(r"\bVALUE\s+(?:IS\s+)?['\"]([\w-]+)", code)
        if literal and declared:
            values[declared] = literal[1]
        fd = re.match(r"[FS]D\s+([\w-]+)", code)
        if fd:
            described = fd[1]
            files[described] = described
            bare.add(described)
        elif proc or re.match(r"(WORKING-STORAGE|LINKAGE|LOCAL-STORAGE)\b", code):
            described = ""
        elif described and (record := re.match(r"0?1\s+([\w-]+)", code)):
            files[record[1]] = described
            bare.discard(described)
        heading = re.fullmatch(r"([A-Z0-9][\w-]*)( SECTION)?\.", code)
        # Inside a sentence, a name on its own line is the last word of a statement.
        starts, ended = ended, code.endswith(".") or code in DIRECTIVES
        if (
            proc
            and starts
            and heading
            and heading[1]
            not in {
                "EXIT",
                "GOBACK",
                "CONTINUE",
                "END-IF",
                "END-PERFORM",
                "END-EVALUATE",
                "END-EXEC",
                "ELSE",
            }
            and not heading[1].startswith("END-")
        ):
            if scope != root:
                scope.end_line = line - 1
            scope = child("section" if heading[2] else "paragraph", heading[1])
            symbols.append(scope)
            continue
        said = unquoted(code)
        for m in re.finditer(r"(?<![\w-])COPY\s+['\"]?([\w-]+)", said):
            ref("COPIES", m[1])
        for m in re.finditer(
            r"(?<![\w-])PERFORM\s+([\w-]+)(?:\s+THRU\s+([\w-]+))?", said
        ):
            if (
                m[1] not in {"UNTIL", "VARYING", "WITH", "TIMES", "TEST"}
                and not m[1].isdigit()
            ):
                for name in filter(None, m.groups()):
                    ref("PERFORMS", program + "." + name)
        for m in re.finditer(r"(?<![\w-])GO\s+TO\s+([\w-]+)", said):
            ref("GOTO", program + "." + m[1])
        for m in re.finditer(r"(?<![\w-])CALL\s+(['\"]?)([\w-]+)\1", said):
            if m[1]:
                ref("CALLS_PROGRAM", m[2])
            else:
                transfers.append((scope, m[2], line, False))
        if "EXEC SQL" in code or "EXEC CICS" in code:
            sql = code
            sql_line = line
        elif sql:
            sql += " " + code
        if sql and "END-EXEC" in sql:
            if "EXEC SQL" in sql:
                for access, name in table_access(sql):
                    ref(access, "table:" + name, sql_line)
            else:
                link = re.search(
                    r"(LINK|XCTL)\s+PROGRAM\s*\(\s*(['\"]?)([\w-]+)\2", sql
                )
                if link and link[2]:
                    ref("CALLS_PROGRAM", link[3], sql_line)
                elif link:
                    transfers.append((scope, link[3], sql_line, link[1] == "XCTL"))
                # DATASET is the older spelling of FILE and still the common one.
                file = re.search(r"\b(?:FILE|DATASET)\s*\(\s*(['\"]?)([\w-]+)", sql)
                if file:
                    # A variable file name resolves to its declared VALUE.
                    name = file[2] if file[1] else values.get(file[2], file[2])
                    # Browsing (STARTBR, READNEXT, ENDBR) only reads.
                    writes = re.search(r"EXEC CICS\s+(?:WRITE|REWRITE|DELETE)\b", sql)
                    ref(
                        "WRITES" if writes else "READS",
                        "file:" + name,
                        sql_line,
                    )
            sql = ""
        for m in re.finditer(
            r"(?<![\w-])(READ|WRITE|REWRITE|DELETE)\s+([\w-]+)", said if proc else ""
        ):
            if m[2] in files:
                access = "READS" if m[1] == "READ" else "WRITES"
                ref(access, "file:" + files[m[2]])
            elif m[1] in ("WRITE", "REWRITE") and not sql:
                changes.append((scope, m[2], line))
    # A record that is not declared here can only be that of the file without one.
    if len(bare) == 1:
        for scope, name, line in changes:
            if name not in fields and name != "END-EXEC":
                refs.append([scope.qualname, "WRITES", "file:" + min(bare), line])
    moves = Moves(lines, values, fields)
    named = started(moves, [t[1:] for t in transfers])
    for (scope, name, line, _), programs in zip(transfers, named):
        if name in values and name not in moves.into:
            targets = [values[name]]  # it never holds anything else
        else:
            targets = [f"held:{p}:{at}" for p, at in programs.items()]
        for target in targets or ["dynamic:" + name]:
            refs.append([scope.qualname, "CALLS_PROGRAM", target, line])
    for n in symbols[1:]:
        n.metrics.sloc = n.end_line - n.start_line + 1
        n.metrics.complexity = 1 + sum(
            bool(re.match(r"(IF|WHEN|PERFORM UNTIL)\b", c))
            for c, i in lines
            if n.start_line <= i <= n.end_line
        )
    return {
        "nodes": [n.model_dump() for n in symbols],
        "refs": refs,
        "aliases": {},
        "types": {},
        "tables": {},
        "bases": {},
        "lists": tables(lines),
    }


def contract(source):
    props = {}
    warnings = []
    last = None
    for code, _ in normalize(source):
        enum = re.match(r"88\s+([\w-]+)\s+VALUE\s+['\"]?([\w-]+)", code)
        if enum and last:
            props[last].setdefault("enum", []).append(enum[2])
        m = re.search(r"^\d+\s+([\w-]+).*?\bPIC(?:TURE)?\s+([SX9V0-9()]+)", code)
        if not m:
            continue
        key, pic = m.groups()

        def digits(s):
            return sum(int(v or 1) for v in re.findall(r"[9X](?:\((\d+)\))?", s))

        if pic.startswith("X"):
            prop = {"type": "string", "maxLength": digits(pic)}
        else:
            whole, _, frac = pic.lstrip("S").partition("V")
            scale = digits(frac)
            prop = {
                "type": "number" if scale else "integer",
                "multipleOf": 10**-scale,
                "x-precision": digits(whole) + scale,
                "x-scale": scale,
            }
        count = re.search(r"\bOCCURS\s+(\d+)", code)
        if count:
            prop = {
                "type": "array",
                "items": prop,
                "minItems": int(count[1]),
                "maxItems": int(count[1]),
            }
        if "REDEFINES" in code:
            warnings.append(key + " redefines another field")
            other = re.search(r"REDEFINES\s+([\w-]+)", code)
            prop = {"oneOf": [prop, props.get(other[1], {}) if other else {}]}
        props[key] = prop
        last = key
    return {"type": "object", "properties": props, "x-warnings": warnings}


def definitions(item):
    path, source = item
    lines = source.splitlines()
    root = symbol("module", "cbl", path, Path(path).stem, end_line=max(1, len(lines)))
    nodes = [root]
    refs = []
    for m in re.finditer(
        r"(?ims)^\s*DEFINE\s+TRANSACTION\(([^)]+)\)(.*?)(?=^\s*DEFINE\s+|\Z)", source
    ):
        program = re.search(r"PROGRAM\(([^)]+)\)", m[2], re.I)
        if not program:
            continue
        line = source.count("\n", 0, m.start(1)) + 1
        n = symbol(
            "cics_txn",
            "cbl",
            path,
            m[1].upper(),
            parent_id=root.id,
            start_line=line,
            end_line=line + m[2].count("\n"),
            is_entry_point=True,
        )
        nodes.append(n)
        refs.append([n.qualname, "EXECUTES", program[1].upper(), line])
    return {
        "nodes": [n.model_dump() for n in nodes],
        "refs": refs,
        "aliases": {},
        "types": {},
        "tables": {},
        "bases": {},
    }


def field_references(graph, edges, link):
    from collections import defaultdict

    copies = defaultdict(set)
    for e in edges.values():
        if e.kind == "COPIES":
            copies[e.src].add(e.dst)
    fields = defaultdict(list)
    paragraphs = defaultdict(list)
    for n in graph.nodes.values():
        if n.kind == "field":
            fields[n.parent_id].append(n)
        if n.kind == "paragraph":
            paragraphs[n.parent_id].append(n)
    for program, blocks in paragraphs.items():
        available = defaultdict(list)
        seen = set()
        todo = list(copies[program])
        while todo:
            i = todo.pop()
            if i in seen:
                continue
            seen.add(i)
            todo.extend(copies[i])
            for n in fields[i]:
                available[n.name].append(n)
        if not available:
            continue
        lines = normalize(graph.sources[graph.nodes[program].path])
        for block in blocks:
            for code, line in lines:
                if not block.start_line < line <= block.end_line:
                    continue
                if not re.match(r"^(MOVE|COMPUTE|READ|WRITE)\b", code):
                    continue
                left, sep, right = re.sub(
                    r"\b(?:INTO|FROM|TO)\b", "=", code, count=1
                ).partition("=")
                if not sep:
                    continue
                for part, write in [
                    (left, code.startswith("COMPUTE")),
                    (right, not code.startswith(("COMPUTE", "WRITE"))),
                ]:
                    for token in re.findall(r"[\w-]+", part):
                        found = available.get(token, [])
                        if len(found) == 1:
                            link(block, found[0], "WRITES" if write else "READS", line)

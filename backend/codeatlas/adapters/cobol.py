import re
from pathlib import Path

from ..models import symbol


def normalize(source):
    result = []
    for i, raw in enumerate(source.splitlines(), 1):
        fixed = len(raw) > 6 and not raw[:6].strip(" 0123456789") and raw[6] in " */-Dd"
        if fixed and raw[6] in "*/Dd":
            continue
        code = (raw[7:72] if fixed else raw).split("*>", 1)[0].strip().upper()
        if fixed and raw[6] == "-" and result:
            old, line = result[-1]
            result[-1] = (old + " " + code, line)
        elif code:
            result.append((code, i))
    return result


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
    files = set()
    sql = ""
    sql_line = 0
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
        decl = re.match(r"\d+\s+([\w-]+).*?\bVALUE\s+(?:IS\s+)?['\"]([\w-]+)", code)
        if decl:
            values[decl[1]] = decl[2]
        fd = re.match(r"FD\s+([\w-]+)", code)
        if fd:
            files.add(fd[1])
        heading = re.fullmatch(r"([A-Z0-9][\w-]*)( SECTION)?\.", code)
        if (
            proc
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
        for m in re.finditer(r"\bCOPY\s+['\"]?([\w-]+)", code):
            ref("COPIES", m[1])
        for m in re.finditer(r"\bPERFORM\s+([\w-]+)(?:\s+THRU\s+([\w-]+))?", code):
            if (
                m[1] not in {"UNTIL", "VARYING", "WITH", "TIMES", "TEST"}
                and not m[1].isdigit()
            ):
                for name in filter(None, m.groups()):
                    ref("PERFORMS", program + "." + name)
        for m in re.finditer(r"\bGO\s+TO\s+([\w-]+)", code):
            ref("GOTO", program + "." + m[1])
        for m in re.finditer(r"\bCALL\s+(['\"]?)([\w-]+)\1", code):
            ref("CALLS_PROGRAM", m[2] if m[1] else values.get(m[2], "dynamic:" + m[2]))
        if "EXEC SQL" in code or "EXEC CICS" in code:
            sql = code
            sql_line = line
        elif sql:
            sql += " " + code
        if sql and "END-EXEC" in sql:
            if "EXEC SQL" in sql:
                for verb, name in re.findall(
                    r"\b(FROM|JOIN|UPDATE|INTO)\s+([\w.-]+)", sql
                ):
                    ref(
                        "READS" if verb in {"FROM", "JOIN"} else "WRITES",
                        "table:" + name.rstrip("."),
                        sql_line,
                    )
            else:
                link = re.search(
                    r"(?:LINK|XCTL)\s+PROGRAM\s*\(\s*(['\"]?)([\w-]+)\1", sql
                )
                if link:
                    ref(
                        "CALLS_PROGRAM",
                        link[2]
                        if link[1]
                        else values.get(link[2], "dynamic:" + link[2]),
                        sql_line,
                    )
                file = re.search(r"\bFILE\s*\(['\"]?([\w-]+)", sql)
                if file:
                    ref(
                        "READS" if " READ" in sql else "WRITES",
                        "file:" + file[1],
                        sql_line,
                    )
            sql = ""
        rw = re.match(r"(READ|WRITE)\s+([\w-]+)", code)
        if rw and rw[2] in files:
            ref("READS" if rw[1] == "READ" else "WRITES", "file:" + rw[2])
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


def paragraph_flow(g, n):
    from ..flow import Diagram, Road, Stop

    d = Diagram()
    stack = []
    for code, line in normalize(g.sources[n.path]):
        if not n.start_line < line <= n.end_line:
            continue
        op = code.split()[0].rstrip(".")
        calls = [
            e.dst
            for e in g.edges
            if e.src == n.id
            and e.kind in {"PERFORMS", "CALLS_PROGRAM"}
            and any(v.line == line for v in e.evidence)
        ]
        stop = Stop(
            id=str(line), line=line, symbol=n.id, label=code, kind=op, callees=calls
        )
        if d.stops and not d.stops[-1].label.startswith(
            ("GO TO", "STOP RUN", "GOBACK")
        ):
            prev = d.stops[-1]
            d.roads.append(
                Road(
                    src=prev.id, dst=stop.id, label="true" if prev.kind == "IF" else ""
                )
            )
        d.stops.append(stop)
        if op in {"IF", "EVALUATE"} or code.startswith("PERFORM UNTIL"):
            stack.append([op, stop.id, None])
        elif stack and op in {"ELSE", "WHEN"}:
            d.roads.append(Road(src=stack[-1][1], dst=stop.id, label=op.lower()))
            stack[-1][2] = stop.id
        elif stack and op.startswith("END-"):
            head, start, branch = stack.pop()
            if head == "PERFORM":
                d.roads.append(Road(src=stop.id, dst=start, label="repeat"))
            elif not branch:
                d.roads.append(Road(src=start, dst=stop.id, label="false"))
    return d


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

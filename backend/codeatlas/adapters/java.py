"""Java adapter: brace-aware declarations, Spring routes, JPA/JDBC data access and calls."""

import re
from bisect import bisect_right
from pathlib import Path

from ..models import symbol

KEYWORDS = set(
    """if for while switch catch return synchronized throw new super this else do try
    assert case yield""".split()
)
BUILTIN_HEADS = set(
    """String Integer Long Double Float Boolean Math System Objects List Map Set Arrays
    Collections Optional Stream Collectors BigDecimal LocalDate LocalDateTime Instant UUID
    Exception RuntimeException IllegalArgumentException IllegalStateException
    NullPointerException ArrayList HashMap HashSet LinkedHashMap StringBuilder""".split()
)
LITERALS = re.compile(
    r"""//[^\n]*|/\*.*?\*/|\"\"\".*?\"\"\"|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'""",
    re.DOTALL,
)
ANNOTATION = re.compile(
    r"@(?!interface)[\w.]+(\s*\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\))?"
)


def clean(source):
    """Blank comments and string bodies while preserving every offset and newline."""

    def blank(m):
        text = m[0]
        if text.startswith("/"):
            return re.sub(r"[^\n]", " ", text)
        quote = 3 if text.startswith('"""') else 1
        return text[:quote] + re.sub(r"[^\n]", " ", text[quote:-quote]) + text[-quote:]

    return LITERALS.sub(blank, source)


def closing(text, start):
    """Offset of the bracket matching text[start]."""
    opener = text[start]
    closer = {"{": "}", "(": ")", "[": "]"}[opener]
    depth = 0
    for i in range(start, len(text)):
        if text[i] == opener:
            depth += 1
        elif text[i] == closer:
            depth -= 1
            if not depth:
                return i
    return len(text) - 1


def members(text, start, end):
    """Yield (header_start, header_end, body_start, body_end) at one brace level."""
    i = begin = start
    while i < end:
        c = text[i]
        if c == "(":
            i = closing(text, i)
        elif c == ";":
            yield begin, i, None, None
            begin = i + 1
        elif c == "{":
            close = closing(text, i)
            header = text[begin:i]
            # An initializer such as `int[] a = {1}` is a field, not a block.
            if ANNOTATION.sub("", header).rstrip().endswith(("=", "]", ",")):
                i = close
            else:
                yield begin, i, i + 1, close
                i = close
                begin = i + 1
        i += 1


def chain_before(code, close):
    """The call that ends at code[close] == ")", as `a.b` or `a.b().c`."""
    depth = 0
    for start in range(close, -1, -1):
        depth += {")": 1, "(": -1}.get(code[start], 0)
        if not depth:
            break
    else:
        return None
    named = re.search(
        r"((?:[A-Za-z_]\w*\s*\.\s*)*[A-Za-z_]\w*)\s*(?:<[^>()]*>)?\s*$", code[:start]
    )
    if not named or named[1] in KEYWORDS:
        return None
    name = re.sub(r"\s+", "", named[1])
    before = code[: named.start(1)].rstrip()
    if not before.endswith("."):
        return name
    before = before[:-1].rstrip()
    if not before.endswith(")"):
        return None
    earlier = chain_before(code, len(before) - 1)
    return earlier and earlier + "()." + name


def mapping_of(text):
    found = re.search(
        r"@(Get|Post|Put|Delete|Patch|Request)Mapping\b(\s*\([^)]*\))?", text
    )
    if not found:
        return None
    arguments = found[2] or ""
    url = re.search(r'"([^"]*)"', arguments)
    verb = found[1].upper()
    if verb == "REQUEST":
        method = re.search(r"RequestMethod\.(\w+)", arguments)
        verb = method[1] if method else "ANY"
    return verb, url[1] if url else ""


def parse(item):
    path, source = item
    text = clean(source)
    lines = source.splitlines()
    total = max(1, len(lines))
    starts = [0] + [m.end() for m in re.finditer("\n", source)]

    def line_of(offset):
        return bisect_right(starts, offset)

    package = re.search(r"(?m)^\s*package\s+([\w.]+)\s*;", text)
    prefix = package[1] + "." if package else ""
    root = symbol(
        "module", "java", path, prefix + Path(path).stem + ".<file>", end_line=total
    )
    root.name = Path(path).stem
    root.metrics.sloc = sum(bool(x.strip()) for x in text.splitlines())
    nodes = [root]
    refs = []
    aliases = {}
    types = {}
    returns = {}
    bases = {}
    tables = {}
    wildcards = {}
    imports = {}
    stars = [package[1]] if package else []
    for m in re.finditer(r"(?m)^\s*import\s+(static\s+)?([\w.]+?)(\.\*)?\s*;", text):
        if m[3]:
            stars.append(m[2])
            continue
        imports[m[2].rsplit(".", 1)[-1]] = m[2]
        if not m[2].startswith(("java.", "javax.", "jakarta.", "org.springframework.")):
            refs.append([root.qualname, "IMPORTS", m[2], line_of(m.start(2))])
        else:
            refs.append(
                [root.qualname, "IMPORTS", m[2].rsplit(".", 1)[0], line_of(m.start(2))]
            )

    def body_refs(method, cls, begin, end, variables):
        q = method.qualname
        code = text[begin:end]
        for m in re.finditer(
            r"\b([A-Z]\w*)(?:<[^>;=()]*>)?(?:\[\])?\s+([a-z_]\w*)\s*(?=[=;:)])", code
        ):
            variables[m[2]] = m[1]
        for m in re.finditer(
            r"\bvar\s+([a-z_]\w*)\s*=\s*(?:new\s+)?([A-Za-z_][\w.]*)\s*\(", code
        ):
            variables[m[1]] = "~" + m[2]
        # A call on the result of a call: accounts.findById(id).getBalance().
        for m in re.finditer(r"\)\s*\.\s*([A-Za-z_]\w*)\s*\(", code):
            earlier = chain_before(code, m.start())
            if earlier:
                refs.append(
                    [
                        q,
                        "MAYBE_CALLS",
                        earlier + "()." + m[1],
                        line_of(begin + m.start(1)),
                    ]
                )
        for name, kind in variables.items():
            types[q + "." + name] = kind
        for m in re.finditer(
            r"(?<![\w.])(new\s+)?((?:[A-Za-z_]\w*\s*\.\s*)*[A-Za-z_]\w*)\s*(?:<[^>()]*>)?\s*\(",
            code,
        ):
            target = re.sub(r"\s+", "", m[2])
            line = line_of(begin + m.start(2))
            head, _, tail = target.partition(".")
            if target in KEYWORDS or head in BUILTIN_HEADS:
                continue
            if head in ("this", "super") and tail:
                owner = cls.qualname
                if head == "super" and bases.get(cls.qualname):
                    owner = bases[cls.qualname][0]
                target = owner + "." + tail
                head = owner
            refs.append([q, "CALLS", target, line])
            declared = variables.get(head, "")
            if declared.endswith(("Repository", "Dao")) and tail:
                entity = declared.removesuffix("Repository").removesuffix("Dao")
                write = re.match(r"(save|delete|insert|update|persist|remove)", tail)
                refs.append([q, "DATA_WRITE" if write else "DATA_READ", entity, line])
        for m in re.finditer(r'"((?:\\.|[^"\\\n])*)"', source[begin:end]):
            sql = m[1]
            if not re.match(r"\s*(?:select|insert|update|delete|with)\b", sql, re.I):
                continue
            for verb, table in re.findall(
                r"\b(FROM|JOIN|INTO|UPDATE)\s+([\w.]+)", sql, re.I
            ):
                refs.append(
                    [
                        q,
                        "READS" if verb.upper() in ("FROM", "JOIN") else "WRITES",
                        "table:" + table.upper(),
                        line_of(begin + m.start()),
                    ]
                )

    def declare_class(header, raw, header_start, body_start, body_end, owner):
        found = re.search(r"\b(class|interface|record|enum)\s+(\w+)", header)
        name = found[2]
        qual = (owner.qualname + "." if owner else prefix) + name
        node = symbol(
            "class",
            "java",
            path,
            qual,
            parent_id=owner.id if owner else root.id,
            start_line=line_of(header_start + len(raw) - len(raw.lstrip())),
            end_line=line_of(body_end),
        )
        node.metrics.sloc = node.end_line - node.start_line + 1
        nodes.append(node)
        aliases.update({qual + "." + k: v for k, v in imports.items()})
        wildcards[qual] = stars
        parents = []
        for clause in re.findall(
            r"\b(?:extends|implements)\s+([\w.<>, ]+?)(?=\bimplements\b|$)",
            header[found.end() :].strip(),
        ):
            parents += [
                p.strip()
                for p in re.sub(r"<[^<>]*(?:<[^<>]*>)?>", "", clause).split(",")
                if p.strip()
            ]
        bases[qual] = parents
        for parent in parents:
            refs.append([qual, "INHERITS", parent, node.start_line])
        if re.search(r"@Entity\b", raw):
            table = re.search(r'@Table\s*\([^)]*?name\s*=\s*"([^"]+)"', raw)
            tables[qual] = table[1] if table else name
            refs.append([qual, "MAPS_TO", "table:" + tables[qual], node.start_line])
        request = mapping_of(raw)
        base = request[1].rstrip("/") if request else ""
        fields = {}
        entries = list(members(text, body_start, body_end))
        for a, b, c, _ in entries:
            if c is not None:
                continue
            field = re.match(
                r"\s*(?:(?:public|protected|private|static|final|volatile|transient)\s+)*"
                r"([A-Z]\w*)(?:<[^;=]*>)?(?:\[\])?\s+([a-z_]\w*)\s*(?:=|$)",
                ANNOTATION.sub("", text[a:b]),
            )
            if field:
                fields[field[2]] = field[1]
        if found[1] == "record":
            for kind, field in re.findall(r"\b([A-Z]\w*)\s+([a-z]\w*)", header):
                fields[field] = kind
        types.update({qual + "." + k: v for k, v in fields.items()})
        # Spring Data supplies these lookups, so the source never declares them.
        entity = re.search(r"\b\w*Repository\s*<\s*([A-Z]\w*)", header)
        if entity:
            for finder in ("findById", "getById", "getReferenceById"):
                returns[qual + "." + finder] = entity[1]
        for a, b, c, d in entries:
            head_text = text[a:b]
            plain = ANNOTATION.sub(lambda m: " " * len(m[0]), head_text)
            if re.search(r"\b(class|interface|record|enum)\s+\w+", plain):
                if c is not None:
                    declare_class(plain, source[a:b], a, c, d, node)
                continue
            method = re.search(r"([A-Za-z_]\w*)\s*\(", plain)
            if not method or "=" in plain[: method.start()] or method[1] in KEYWORDS:
                continue
            signature = plain[: method.start()].strip()
            if c is None and not signature:
                continue
            first = a + len(plain) - len(plain.lstrip())
            mname = method[1]
            mqual = qual + "." + mname
            if any(n.qualname == mqual for n in nodes):
                mqual += "~" + str(line_of(first))
            child = symbol(
                "method",
                "java",
                path,
                mqual,
                parent_id=node.id,
                start_line=line_of(first),
                end_line=line_of(d if d is not None else b),
                is_entry_point=mname == "main" and "static" in signature,
            )
            gives = re.search(r"\b([A-Z]\w*(?:\s*<[^()]*>)?)\s*$", signature)
            if gives:
                returns[mqual] = re.sub(r"\s+", "", gives[1])
            child.name = mname
            child.metrics.sloc = child.end_line - child.start_line + 1
            nodes.append(child)
            variables = dict(fields)
            close = closing(plain, method.end() - 1)
            for kind, argument in re.findall(
                r"\b([A-Z]\w*)(?:<[^()]*?>)?(?:\[\]|\.\.\.)?\s+([a-z_]\w*)",
                plain[method.end() : close],
            ):
                variables[argument] = kind
            route = mapping_of(source[a:b])
            if route:
                label = (
                    route[0]
                    + " "
                    + ((base + "/" + route[1].lstrip("/")).rstrip("/") or "/")
                )
                annotated = a + source[a:b].find("@")
                endpoint = symbol(
                    "endpoint",
                    "java",
                    path,
                    label,
                    parent_id=node.id,
                    start_line=line_of(annotated),
                    end_line=child.end_line,
                    is_entry_point=True,
                    layer="api",
                )
                nodes.append(endpoint)
                refs.append([label, "ROUTES_TO", mqual, endpoint.start_line])
            if c is not None:
                child.metrics.complexity = 1 + len(
                    re.findall(r"\b(?:if|for|while|case|catch)\b|&&|\|\||\?", text[c:d])
                )
                body_refs(child, node, c, d, variables)

    for a, b, c, d in members(text, 0, len(text)):
        header = ANNOTATION.sub(lambda m: " " * len(m[0]), text[a:b])
        if c is not None and re.search(
            r"\b(class|interface|record|enum)\s+\w+", header
        ):
            declare_class(header, source[a:b], a, c, d, None)

    layer = (
        "api"
        if re.search(r"@(Rest)?Controller\b", text)
        else "service"
        if re.search(r"@Service\b", text)
        else "data"
        if re.search(r"@(Repository|Entity)\b|\bextends\s+\w*Repository\b", text)
        else ""
    )
    if layer:
        for n in nodes:
            n.layer = layer
    return {
        "nodes": [n.model_dump() for n in nodes],
        "refs": refs,
        "aliases": aliases,
        "bases": bases,
        "tables": tables,
        "types": types,
        "returns": returns,
        "wildcards": wildcards,
    }

"""Fortran adapter: fixed and free form program units, calls, USE, COMMON and file I/O."""

import re
from pathlib import Path

from ..models import symbol

FIXED = {".f", ".for", ".f77", ".ftn"}
SUFFIXES = [*sorted(FIXED), ".f90", ".f95", ".f03", ".f08"]
INTRINSICS = set(
    """abs achar acos adjustl adjustr aimag aint all allocated allocate anint any asin
    associated atan atan2 bit_size btest ceiling char cmplx conjg cos cosh count cshift
    date_and_time dble deallocate digits dim dot_product dprod eoshift epsilon exp
    exponent floor format fraction huge iachar iand ibclr ibits ibset ichar ieor index
    int ior ishft ishftc kind lbound len len_trim lge lgt lle llt log log10 logical
    matmul max maxexponent maxloc maxval merge min minexponent minloc minval mod modulo
    mvbits nearest nint not nullify pack precision present print product radix
    random_number random_seed range read real repeat reshape rrspacing scale scan
    selected_int_kind selected_real_kind set_exponent shape sign sin sinh size spacing
    spread sqrt sum system_clock tan tanh tiny transfer transpose trim ubound unpack
    verify write open close inquire rewind backspace if while select case type class
    where forall do call function subroutine intent dimension character integer complex
    common data parameter result then elseif""".split()
)
TYPES = r"(?:(?:pure|elemental|recursive|impure)\s+)*(?:(?:integer|real|logical|complex|character|double\s+precision|type\s*\([^)]*\))(?:\s*\*\s*\d+|\s*\([^)]*\))?\s+)?(?:(?:pure|elemental|recursive|impure)\s+)*"
UNIT = re.compile(
    r"^(?:(program)\s+(\w+)|(module)\s+(?!procedure\b|subroutine\b|function\b)(\w+)$|"
    + TYPES
    + r"(subroutine|function)\s+(\w+))"
)
END_UNIT = re.compile(r"^end(?:\s*(program|module|subroutine|function)(?:\s+\w+)?)?$")


def strip_comment(text):
    """Drop a trailing ! comment that is not inside a string."""
    quote = ""
    for i, c in enumerate(text):
        if quote:
            if c == quote:
                quote = ""
        elif c in "'\"":
            quote = c
        elif c == "!":
            return text[:i]
    return text


def normalize(source, path):
    """Return logical lines as (code, first_line, last_line), continuations joined."""
    fixed = Path(path).suffix.lower() in FIXED
    result = []
    pending = False
    for i, raw in enumerate(source.splitlines(), 1):
        if fixed:
            if raw[:1] in ("c", "C", "*", "!"):
                continue
            body = strip_comment(raw[6:72] if "\t" not in raw[:6] else raw.lstrip())
            continuation = len(raw) > 5 and raw[5] not in " 0\t" and raw[:5].isspace()
            label = raw[:5].strip()
            code = body.strip()
            if not code:
                continue
            if continuation and result:
                old, first, _ = result[-1]
                result[-1] = (old + " " + code, first, i)
                continue
            result.append(((label + " " if label.isdigit() else "") + code, i, i))
        else:
            code = strip_comment(raw).strip()
            if not code or code.startswith("#"):
                continue
            joined = code.startswith("&")
            code = code.lstrip("&").strip()
            more = code.endswith("&")
            code = code.rstrip("&").strip()
            if (pending or joined) and result:
                old, first, _ = result[-1]
                result[-1] = (old + " " + code, first, i)
            else:
                result.append((code, i, i))
            pending = more
    return result


def lower(code):
    """Lower-case code while keeping string literals (file names, SQL) intact."""
    return "".join(
        part if part[:1] in ("'", '"') else part.lower()
        for part in re.split(r"""('[^']*'|"[^"]*")""", code)
    )


def units(source, path):
    """Yield program units with their own logical lines, innermost ownership."""
    found = []
    stack = []
    for code, first, last in normalize(source, path):
        low = lower(code)
        end = END_UNIT.match(low)
        if end:
            if stack:
                stack.pop()["end"] = last
            continue
        match = UNIT.match(low)
        if match:
            kind = match[1] or match[3] or match[5]
            name = match[2] or match[4] or match[6]
            unit = {
                "kind": kind,
                "name": name,
                "start": first,
                "end": last,
                "parent": stack[-1] if stack else None,
                "lines": [],
            }
            found.append(unit)
            stack.append(unit)
            continue
        if stack:
            stack[-1]["lines"].append((code, first, last))
            stack[-1]["end"] = last
    return found


def parse(item):
    path, source = item
    total = max(1, len(source.splitlines()))
    stem = Path(path).stem.lower()
    root = symbol("module", "f", path, stem + ".<file>", end_line=total)
    root.name = Path(path).stem
    root.metrics.sloc = len(normalize(source, path))
    nodes = [root]
    refs = []
    wildcards = {}
    qualnames = {}

    for unit in units(source, path):
        parent = unit["parent"]
        owner = qualnames[id(parent)] if parent else None
        name = unit["name"]
        # Internal procedures belong to their host; module procedures to the module.
        qual = owner.qualname + "." + name if owner else name
        kind = {"program": "program", "module": "module"}.get(unit["kind"], "function")
        node = symbol(
            kind,
            "f",
            path,
            qual,
            parent_id=owner.id if owner else root.id,
            start_line=unit["start"],
            end_line=unit["end"],
            is_entry_point=kind == "program",
        )
        qualnames[id(unit)] = node
        nodes.append(node)
        node.metrics.sloc = len(unit["lines"]) + 2
        node.metrics.complexity = 1 + sum(
            bool(re.match(r"(?:else\s*)?if\s*\(|do\b|case\s*\(", lower(c)))
            for c, _, _ in unit["lines"]
        )
        # A host module's imports are visible inside its procedures.
        inherited = list(wildcards.get(owner.qualname, [])) if owner else []
        wildcards[qual] = inherited + ([owner.qualname] if owner else [])
        files = {}
        arrays = set()

        for code, line, _ in unit["lines"]:
            low = lower(code)

            def ref(kind, target, at=line, source=qual):
                refs.append([source, kind, target, at])

            use = re.match(r"use\s*(?:,\s*\w+\s*::\s*|::\s*|\s+)(\w+)", low)
            if use:
                ref("IMPORTS", use[1])
                wildcards[qual].append(use[1])
                continue
            include = re.match(r"#?include\s+['\"]([^'\"]+)['\"]", low)
            if include:
                ref("COPIES", Path(include[1]).stem.lower())
                continue
            common = re.match(r"common\s*/\s*(\w+)\s*/", low)
            if common:
                ref("READS", "common:" + common[1])
                continue
            if "::" in low or re.match(r"(?:dimension|integer|real)\b", low):
                arrays.update(re.findall(r"(\w+)\s*\(", low.split("::")[-1]))
            opened = re.match(r"open\s*\((.*)\)", low)
            if opened:
                unit_id = re.search(r"(?:unit\s*=\s*)?(\w+)", opened[1])
                file = re.search(r"file\s*=\s*['\"]([^'\"]+)['\"]", opened[1], re.I)
                if unit_id and file:
                    files[unit_id[1]] = file[1]
                continue
            for verb, unit_id in re.findall(
                r"\b(read|write)\s*\(\s*(?:unit\s*=\s*)?(\w+)", low
            ):
                if unit_id in files:
                    ref(
                        "READS" if verb == "read" else "WRITES",
                        "file:" + files[unit_id],
                    )
            if "exec sql" in low:
                for verb, table in re.findall(
                    r"\b(from|join|into|update)\s+([\w.]+)", low
                ):
                    ref(
                        "READS" if verb in ("from", "join") else "WRITES",
                        "table:" + table.upper(),
                    )
                continue
            bare = re.sub(r"""'[^']*'|"[^"]*\"""", "''", low)
            for target in re.findall(r"\bcall\s+(\w+)", bare):
                ref("CALLS", target)
            bare = re.sub(r"\bcall\s+\w+", "", bare)
            if re.match(r"(?:integer|real|logical|complex|character|type\s*\()", bare):
                continue
            # f(x) may be a function or an array, so only link names that resolve.
            for target in re.findall(r"(?<![%\w])([a-z_]\w*)\s*\(", bare):
                if target not in INTRINSICS and target not in arrays:
                    ref("MAYBE_CALLS", target)

    return {
        "nodes": [n.model_dump() for n in nodes],
        "refs": refs,
        "aliases": {},
        "types": {},
        "tables": {},
        "bases": {},
        "wildcards": wildcards,
    }

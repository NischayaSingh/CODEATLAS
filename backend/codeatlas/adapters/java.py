"""Minimal Java adapter. Mark unresolved calls explicitly in the shared resolver."""

import re
from pathlib import Path

from ..models import symbol


def parse(item):
    path, source = item
    lines = source.splitlines()
    pkg = re.search(r"(?m)^\s*package\s+([\w.]+);", source)
    prefix = pkg[1] + "." if pkg else ""
    root = symbol(
        "module", "java", path, prefix + Path(path).stem, end_line=max(1, len(lines))
    )
    root.metrics.sloc = len(lines)
    nodes = [root]
    refs = []
    owner = root
    method = None
    depth = 0
    start_depth = 0
    for i, line in enumerate(lines, 1):
        text = line.partition("//")[0].strip()
        klass = re.search(r"\b(?:class|interface|record)\s+(\w+)", text)
        if klass:
            owner = symbol(
                "class",
                "java",
                path,
                prefix + klass[1],
                parent_id=root.id,
                start_line=i,
                end_line=len(lines),
            )
            nodes.append(owner)
        imp = re.match(r"import\s+([\w.]+);", text)
        if imp:
            refs.append([root.qualname, "IMPORTS", imp[1], i])
        decl = re.match(
            r"(?:public|protected|private|static|final|synchronized|abstract|\s)+[\w<>\[\].]+\s+(\w+)\([^;]*\)\s*(?:throws\s+[\w., ]+)?\s*\{",
            text,
        )
        if decl:
            method = symbol(
                "method",
                "java",
                path,
                owner.qualname + "." + decl[1],
                parent_id=owner.id,
                start_line=i,
                end_line=i,
                is_entry_point=decl[1] == "main",
            )
            nodes.append(method)
            start_depth = depth
        if method:
            for name in re.findall(r"\b([\w.]+)\s*\(", text.split("{", 1)[-1]):
                if name not in {"if", "while", "switch", "for", "catch", "return"}:
                    refs.append([method.qualname, "CALLS", name, i])
            method.end_line = i
        depth += text.count("{") - text.count("}")
        if method and depth <= start_depth:
            method = None
    return {
        "nodes": [n.model_dump() for n in nodes],
        "refs": refs,
        "aliases": {},
        "bases": {},
        "tables": {},
        "types": {},
    }

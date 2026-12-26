from importlib.metadata import entry_points
from pathlib import Path
from typing import Protocol

from . import cobol, fortran, java, script, solidity


class Parser(Protocol):
    def __call__(self, item: tuple[str, str]) -> dict: ...


def registry(python: Parser) -> dict[str, Parser]:
    adapters = {
        ext: cobol.parse
        for ext in [".cbl", ".cob", ".cobol", ".cpy", ".copy", ".jcl", ".proc"]
    }
    adapters[".py"] = python
    adapters[".csd"] = cobol.definitions
    adapters[".java"] = java.parse
    adapters.update({ext: fortran.parse for ext in fortran.SUFFIXES})
    adapters.update({ext: script.parse for ext in script.SUFFIXES})
    adapters[".sol"] = solidity.parse
    for ep in entry_points(group="codeatlas.adapters"):
        adapters.update(ep.load()())
    return adapters


def suffix(path):
    return Path(path).suffix.lower()

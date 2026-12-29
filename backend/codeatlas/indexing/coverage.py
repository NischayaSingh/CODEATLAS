"""Which files a project has that CodeAtlas does not read, so it can say so."""

from collections import Counter
from pathlib import PurePosixPath

LANGUAGES = {
    "C": ".c .h",
    "C#": ".cs",
    "C++": ".cc .cpp .cxx .hpp",
    "Dart": ".dart",
    "Go": ".go",
    "JavaScript": ".js .jsx .mjs .cjs",
    "Jupyter": ".ipynb",
    "Kotlin": ".kt",
    "PHP": ".php",
    "PL/I": ".pli .pl1",
    "Ruby": ".rb",
    "Rust": ".rs",
    "Scala": ".scala",
    "Solidity": ".sol",
    "SQL": ".sql",
    "Svelte": ".svelte",
    "Swift": ".swift",
    "TypeScript": ".ts .tsx .mts",
    "Visual Basic": ".vb",
    "Vue": ".vue",
}
SUFFIXES = {s: name for name, listed in LANGUAGES.items() for s in listed.split()}


def tally(paths, read):
    """How many source files there are in each language outside `read`."""
    suffixes = (PurePosixPath(p).suffix.lower() for p in paths)
    found = Counter(SUFFIXES[s] for s in suffixes if s in SUFFIXES and s not in read)
    return dict(sorted(found.items(), key=lambda f: (-f[1], f[0])))


def unread(skipped):
    """For example: 34 JavaScript and 12 Solidity files."""
    named = [f"{n:,} {name}" for name, n in list(skipped.items())[:4]]
    rest = sum(skipped.values()) - sum(list(skipped.values())[:4])
    if rest:
        named.append(f"{rest:,} other")
    if not named:
        return ""
    said = " and ".join(filter(None, [", ".join(named[:-1]), named[-1]]))
    return f"{said} file{'s' * (sum(skipped.values()) != 1)}"


def gap(skipped, files):
    """A warning when the unread files are a real share of the project."""
    from .engine import ADAPTERS

    # A stored copy holds only what could be read on the day it was made.
    late = {
        name: n
        for name, n in skipped.items()
        if all(s in ADAPTERS for s in LANGUAGES[name].split())
    }
    if late:
        return (
            f"This copy was made before CodeAtlas could read {unread(late)} in it. "
            "Add the project again to include them."
        )
    if sum(skipped.values()) * 5 < files:
        return ""
    return (
        f"CodeAtlas cannot read {unread(skipped)} in this project yet, so anything "
        "in them is missing from its maps and reports."
    )

"""Files of a project that do not get into its map, and what they name.

A map can only show uses in the code it was made from. A file that is too large, in a
folder for build output or in a language without a parser can use the same code. If it
does, an edit must not be called safe. So its names are kept, without its text.
"""

import codecs
import os
import re
from functools import lru_cache
from pathlib import Path, PurePosixPath

from ..models import Aside
from .coverage import SUFFIXES

# Files up to this size get into the map.
LARGEST = 1_000_000
# Beyond this, a file is data more often than code.
SEARCHED = 20_000_000
# How much is searched in one project, so that adding it does not take minutes.
MOST_FILES, MOST_BYTES = 3_000, 60_000_000
MOST_WORDS, ALL_WORDS = 20_000, 400_000
# Folders that build tools write to, though some projects keep their own code there.
BUILT = {"build", "dist", "vendor"}
WHY = {
    "large": "it is larger than 1 MB",
    "folder": "it is in a folder for build output or bundled code",
    "language": "its language is not read yet",
}
WORD = re.compile(r"[A-Za-z_$][\w$]{2,}|(?<=[\"'`])/[\w./{}:<>$-]{3,}")
COOKIE = re.compile(rb"^[ \t\f]*#.*?coding[:=][ \t]*([-\w.]+)", re.M)
MARKS = [
    (codecs.BOM_UTF8, "utf-8"),
    # The mark of UTF-32 starts with the one of UTF-16.
    (codecs.BOM_UTF32_LE, "utf-32-le"),
    (codecs.BOM_UTF32_BE, "utf-32-be"),
    (codecs.BOM_UTF16_LE, "utf-16-le"),
    (codecs.BOM_UTF16_BE, "utf-16-be"),
]
# Languages whose files can use each other's code by name.
FAMILIES = [
    {".py", ".ipynb", ".pyx"},
    {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts", ".vue", ".svelte"},
    {".java", ".kt", ".scala"},
    {".cbl", ".cob", ".cobol", ".cpy", ".copy", ".jcl", ".proc", ".csd", ".pli"},
    {".f", ".f03", ".f08", ".f77", ".f90", ".f95", ".for", ".ftn"},
]


def decoded(raw):
    """The text of a source file, and how to write it back: the encoding and its mark.

    Most files are UTF-8. Windows tools also write UTF-16, and old projects are often
    in Latin-1. Such a file was left out before, together with every call in it.
    """
    for mark, encoding in MARKS:
        if raw.startswith(mark):
            return plain(raw[len(mark) :].decode(encoding)), encoding, mark
    start = raw[:4000]
    for encoding, zeros in ("utf-16-le", start[1::2]), ("utf-16-be", start[::2]):
        if zeros and zeros.count(0) > 0.4 * len(zeros) and start.count(0) < len(start):
            return plain(raw.decode(encoding)), encoding, b""
    named = COOKIE.search(b"\n".join(raw[:400].splitlines()[:2]))
    tried = ["utf-8", named[1].decode() if named else "cp1252", "cp1252"]
    for encoding in tried:
        try:
            text = raw.decode(encoding)
        except (UnicodeError, LookupError):
            if b"\0" in raw:
                raise UnicodeError("this is not a text file") from None
            continue
        return plain(text), encoding, b""
    return plain(raw.decode("latin-1")), "latin-1", b""


def plain(text):
    return text.replace("\r\n", "\n").replace("\r", "\n")


def read(path):
    return decoded(Path(path).read_bytes())[0]


def made(path, text):
    """Whether a tool wrote this file from others, as for a bundle for the browser."""
    rows = text.count("\n") + 1
    return ".min." in path or len(text) > 2_000 and len(text) / rows > 300


@lru_cache(maxsize=MOST_FILES)
def named(file, size, changed):
    """The names in a file, each with the first line that has it."""
    text = read(file)
    if made(file, text):
        return None
    if file.endswith(".ipynb"):
        # The code is in strings. A line break in one is not a letter of a name.
        text = text.replace("\\n", "  ").replace('\\"', ' "')
    found = {}
    for number, row in enumerate(text.split("\n"), 1):
        for word in WORD.findall(row):
            if len(found) >= MOST_WORDS:
                return found
            found.setdefault(word, number)
    return found


def set_aside(root, paths, beside, parsed):
    """What the files name that a map of `paths` leaves out, by their path.

    `beside` are source files in folders that are left out as a whole. Also says which
    files were not even searched, in the form that a graph lists its errors.
    """
    found, total, words, missed, over = {}, 0, 0, [], 0
    for path, folder in [*((p, False) for p in paths), *((p, True) for p in beside)]:
        kind = PurePosixPath(path).suffix.lower()
        file = root / path
        if kind not in parsed and kind not in SUFFIXES or kind == ".sql":
            continue
        try:
            if file.is_symlink() or not file.resolve().is_relative_to(root):
                continue
            at = file.stat()
            why = "folder" if folder else "language" if kind not in parsed else "large"
            if why == "large" and at.st_size <= LARGEST:
                continue
            if at.st_size > SEARCHED:
                missed.append(f"{path}: larger than {SEARCHED // 1_000_000} MB")
                continue
            total += at.st_size
            if len(found) >= MOST_FILES or total > MOST_BYTES or words > ALL_WORDS:
                over += 1
                continue
            names = named(str(file), at.st_size, at.st_mtime_ns)
        except (OSError, UnicodeError):
            continue
        if names:
            words += len(names)
            found[path] = Aside(why=why, names=names)
    if over:
        missed.append(
            f"A part of the files outside the map ({over}): too many to search"
        )
    return found, missed


def beside(root, tracked=None, passes=lambda _: True):
    """Source files in the folders of build tools: those of Git, or all that are there."""
    if tracked is None:
        tracked = []
        for directory, dirs, names in os.walk(root):
            here = Path(directory).relative_to(root)
            within = BUILT.intersection(here.parts)
            dirs[:] = [d for d in dirs if d in BUILT or not hidden(d)]
            if within:
                tracked += [(here / n).as_posix() for n in names]
    return sorted(
        p
        for p in tracked
        if BUILT.intersection(PurePosixPath(p).parts[:-1])
        and not any(hidden(d) for d in PurePosixPath(p).parts[:-1] if d not in BUILT)
        and passes(p)
    )


def hidden(folder):
    from .engine import SKIP

    return folder in SKIP or folder.startswith(".")


def telling(name):
    """Whether a name is unlikely to mean something else in another place."""
    mixed = "_" in name.strip("_") or re.search(r"[a-z][A-Z]", name)
    return len(name) >= 8 and bool(mixed)


def uses(aside, name, path, owner=""):
    """The files that name a piece of code, each with the line.

    In another language the same word is often something else, so only a name that
    tells counts there. In the same one it is enough that the file or its folder is
    named too, as an import does.
    """
    kind = PurePosixPath(path).suffix.lower()
    places = {PurePosixPath(path).stem, *PurePosixPath(path).parts[:-1], owner} - {""}
    found = []
    for other, a in aside.items():
        line = a.names.get(name)
        if not line:
            continue
        its = PurePosixPath(other).suffix.lower()
        same = its == kind or any(kind in f and its in f for f in FAMILIES)
        near = same and any(p in a.names for p in places)
        if near or telling(name):
            found.append((other, line))
    return found


def noted(aside, most=3):
    """Which files are only searched for names, for whoever wonders what is missing."""
    left = [p for p, a in aside.items() if a.why != "language"]
    if not left:
        return ""
    more = f" and {len(left) - most} more" if len(left) > most else ""
    return (
        f"Larger than 1 MB or in a folder for build output, so only searched for names: "
        f"{', '.join(left[:most])}{more}."
    )

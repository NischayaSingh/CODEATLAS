"""Versions of a GitHub project, for the hosted copy that has no Git history.

Git itself is not there either, so branches come from the address that `git clone`
asks first, commits from the page's feed and each version as GitHub's own ZIP. None
of them needs an account or counts against the limits of GitHub's API.
"""

import difflib
import re
import tempfile
import xml.etree.ElementTree as ElementTree
import zipfile
from functools import lru_cache
from pathlib import Path, PurePosixPath

import httpx

from ..indexing import past
from ..indexing.aside import decoded
from ..indexing.engine import index
from ..indexing.ingest import extract, useful
from .history import Commit
from .intel import FOLLOWED, SAME

LARGEST = 60_000_000
SHA = re.compile(r"[0-9a-f]{40}")


class Missing(ValueError):
    pass


def read(url, limit=20_000_000):
    """A file from GitHub, given up on when it is larger than expected."""
    try:
        with httpx.stream("GET", url, timeout=30) as reply:
            if reply.status_code != 200:
                raise Missing(
                    "GitHub did not have that version. Is the project public?"
                )
            data = bytearray()
            for block in reply.iter_bytes():
                data += block
                if len(data) > limit:
                    raise ValueError(
                        f"That version is larger than {limit // 1_000_000} MB, which "
                        "is too much to compare here."
                    )
    except httpx.HTTPError as exc:
        raise ValueError("GitHub could not be reached. Try again in a moment.") from exc
    return bytes(data)


def sample(origin):
    """Which sample this is, whose versions come with CodeAtlas, or an empty text."""
    return origin.removeprefix(past.PREFIX) if origin.startswith(past.PREFIX) else ""


def refs(origin):
    """Every branch and tag with its commit, and the default branch as HEAD."""
    if key := sample(origin):
        newest = past.commits(key)[-1].sha
        return {"HEAD": newest, "refs/heads/main": newest}
    data = read(f"https://{origin}.git/info/refs?service=git-upload-pack")
    found = {}
    for line in data.split(b"\n"):
        row = re.search(rb"([0-9a-f]{40}) (HEAD|refs/(?:heads|tags)/[^\0\n]+)", line)
        if row:
            name = row[2].decode(errors="replace")
            # A tag may name a note about a commit; the second line has the commit.
            found[name.removesuffix("^{}")] = row[1].decode()
    return found


def branches(origin):
    heads = "refs/heads/"
    return sorted(n.removeprefix(heads) for n in refs(origin) if n.startswith(heads))


def commits(origin):
    """The newest commits of the default branch, oldest first."""
    if key := sample(origin):
        return past.commits(key)
    feed = ElementTree.fromstring(read(f"https://{origin}/commits.atom"))
    space = "{http://www.w3.org/2005/Atom}"
    found = []
    for entry in feed.iter(space + "entry"):
        sha = SHA.search(entry.findtext(space + "id", ""))
        if sha:
            found.append(
                Commit(
                    sha=sha[0],
                    date=entry.findtext(space + "updated", ""),
                    author=entry.findtext(f"{space}author/{space}name", ""),
                    message=" ".join(entry.findtext(space + "title", "").split()),
                )
            )
    return found[::-1]


@lru_cache(maxsize=32)
def recent(origin, moment):
    """`commits`, asked for once while `moment` stays the same."""
    return commits(origin)


def resolve(origin, name):
    if SHA.fullmatch(name):
        return name
    known = refs(origin)
    for full in (name, "refs/heads/" + name, "refs/tags/" + name):
        if full in known:
            return known[full]
    raise ValueError("Unknown revision")


class Version:
    """One version of a project: its map, and the text of all its files."""

    def __init__(self, graph, files, rules):
        self.graph, self.files, self.rules = graph, files, rules


@lru_cache(maxsize=2)
def version(origin, sha):
    if key := sample(origin):
        graph, files = past.version(key, sha)
        return Version(graph, files, files.get(".codeatlas.yml", ""))
    owner, name = origin.split("/")[1:]
    data = read(f"https://codeload.github.com/{owner}/{name}/zip/{sha}", LARGEST)
    with tempfile.TemporaryDirectory() as directory:
        archive = Path(directory) / "version.zip"
        archive.write_bytes(data)
        # A package is imported by its folder name, so the copy keeps it.
        root = Path(directory).resolve() / name
        root.mkdir()
        try:
            folder = extract(archive, root)
        except (OSError, zipfile.BadZipFile) as exc:
            raise ValueError("That version could not be unpacked.") from exc
        folder = folder.rename(root / name) if folder != root else folder
        files = {}
        for path in sorted(folder.rglob("*")):
            place = path.relative_to(folder).as_posix()
            if path.is_file() and useful(place) and path.stat().st_size <= 1_000_000:
                try:
                    files[place] = decoded(path.read_bytes())[0]
                except UnicodeError:
                    continue
        graph = index(folder, persist=False)
    graph.name = name
    return Version(graph, files, files.get(".codeatlas.yml", ""))


def moves(before, after):
    """Files that were moved: gone in one place, and much the same in another."""
    gone = [p for p in before if p not in after]
    come = [p for p in after if p not in before]
    found = {}
    same = {before[p]: p for p in reversed(gone) if before[p].strip()}
    for path in come:
        old = same.pop(after[path], None)
        if old:
            found[path] = old

    def code(path):
        return PurePosixPath(path).suffix.lower() in FOLLOWED

    gone = [p for p in gone if code(p) and p not in found.values()]
    come = [p for p in come if code(p) and p not in found]
    if len(gone) * len(come) > 2_000:
        return found
    pairs = []
    for old in gone:
        match = difflib.SequenceMatcher(None, b=before[old].splitlines())
        for path in come:
            match.set_seq1(after[path].splitlines())
            if match.real_quick_ratio() > 0.5 and match.quick_ratio() > 0.5:
                pairs.append((match.ratio(), old, path))
    for share, old, path in sorted(pairs, reverse=True):
        if share > 0.5 and path not in found and old not in found.values():
            found[path] = old
    return found


def patch(before, after):
    """What changed between two sets of files, written the way Git writes it."""
    moved = moves(before, after)
    parts = []
    for path in sorted(before.keys() | after.keys()):
        if path in moved.values() and path not in after:
            continue
        old = moved.get(path, path)
        a, b = before.get(old), after.get(path)
        if a == b and old == path:
            continue
        parts.append(f"diff --git a/{old} b/{path}")
        if a is None:
            parts.append("new file mode 100644")
        elif b is None:
            parts.append("deleted file mode 100644")
        elif old != path:
            parts += [f"rename from {old}", f"rename to {path}"]
        parts += difflib.unified_diff(
            (a or "").splitlines(),
            (b or "").splitlines(),
            "/dev/null" if a is None else "a/" + old,
            "/dev/null" if b is None else "b/" + path,
            n=0,
            lineterm="",
        )
    return "".join(p + "\n" for p in parts)


def compare(origin, base, head):
    from .guardian import revisions

    old, new = (version(origin, resolve(origin, ref)) for ref in (base, head))
    change = patch(old.files, new.files)
    if not change:
        raise ValueError(SAME)
    return revisions(old.graph, new.graph, change, new.rules)

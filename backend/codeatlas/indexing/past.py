"""Earlier versions of the samples, which come without their Git history.

Each file in samples/history is written by scripts/sample_history.py. It has the commits,
oldest first, and for each the files that were different in the version before it. So the
newest version is the sample itself, and the others are found by going back from there.
"""

import json
import tempfile
from functools import lru_cache
from pathlib import Path

from .engine import index
from .samples import HERE, SAMPLES, folder, mark, read, unpack
from .store import root_for, workspace

# What a sample is called where a GitHub project has its address.
PREFIX = "sample:"


def origin(g):
    """The name under which the versions of this project are found, if it is a sample."""
    if g.id in SAMPLES:
        return PREFIX + g.id
    if workspace.get():
        # Every visitor has a copy of their own, and its id tells of which sample.
        copies = () if g.version_of else SAMPLES
        return next((PREFIX + k for k in copies if g.id.startswith(mark(k))), "")
    try:
        root = root_for(g.id)
    except KeyError:
        return ""
    # Somebody who started a history of their own in the copy wants to see that one.
    if (root / ".git").exists():
        return ""
    for key in SAMPLES:
        if root == folder(key).resolve():
            return PREFIX + key
    return ""


@lru_cache(maxsize=None)
def record(key):
    path = HERE / "history" / f"{SAMPLES[key].name}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def commits(key):
    from ..analysis.history import Commit

    return [
        Commit(**{k: c[k] for k in ("sha", "date", "author", "message")})
        for c in record(key)["commits"]
    ]


def about(key):
    """What has to be said about these versions, and where the real ones are."""
    found = record(key)
    return found["about"], found.get("link", "")


@lru_cache(maxsize=8)
def files(key):
    """The text of every file of a sample, by its path."""
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        unpack(SAMPLES[key], root)
        found = {}
        for path in sorted(p for p in root.rglob("*") if p.is_file()):
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeError:
                continue
            found[path.relative_to(root).as_posix()] = text
    return found


def version(key, sha):
    """The map of one version, and the text of its files."""
    history = record(key)["commits"]
    if all(c["sha"] != sha for c in history):
        raise ValueError("Unknown revision")
    now = dict(files(key))
    if sha == history[-1]["sha"]:
        return read(SAMPLES[key]), now
    for commit in reversed(history):
        if commit["sha"] == sha:
            break
        for path, text in commit["before"].items():
            if text is None:
                now.pop(path, None)
            else:
                now[path] = text
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory) / SAMPLES[key].name
        for path, text in now.items():
            file = root / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(text, encoding="utf-8")
        return index(root, persist=False), now

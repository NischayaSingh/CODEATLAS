"""Saved versions of a project: a copy with edits in it, beside the original."""

import os
import re
import secrets
import shutil
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel

from .engine import SKIP, db, index
from .ingest import storage, useful
from .store import repos, root_for, workspace

LARGEST_COPY = 300_000_000


class Edited(BaseModel):
    path: str
    added: int
    removed: int


class Version(BaseModel):
    id: str
    name: str
    version_of: str = ""  # empty for the original
    saved: str = ""
    # Who saved it, and the name of the version the edits began from. Known where
    # people have accounts, which is in the hosted copy.
    by: str = ""
    picture: str = ""
    base: str = ""
    files: list[Edited] = []


def table(conn):
    conn.execute(
        "create table if not exists versions("
        "id text primary key, origin text, name text, saved text, patch text)"
    )


def rows():
    """Versions saved on this computer: id -> (the original's id, name, when)."""
    with db() as conn:
        table(conn)
        return {
            key: (origin, name, when)
            for key, origin, name, when in conn.execute(
                "select id,origin,name,saved from versions"
            )
        }


def versions(repo):
    """The original, if it is still there, and its saved versions, oldest first."""
    if workspace.get():
        from ..hosted.projects import versions as stored

        return [Version(**v) for v in stored(repo)]
    made = rows()
    group = made.get(repo, (repo,))[0]
    with db() as conn:
        patches = dict(conn.execute("select id,patch from versions"))
    found = []
    for r in repos():
        origin, _, when = made.get(r["id"], (r["id"], "", ""))
        if origin != group:
            continue
        found.append(
            Version(
                id=r["id"],
                name=r["name"],
                version_of=origin if when else "",
                saved=when,
                files=[
                    Edited(path=path, added=added, removed=removed)
                    for path, (added, removed) in counted(
                        patches.get(r["id"], "")
                    ).items()
                ],
            )
        )
    return sorted(found, key=lambda v: v.saved)


def counted(patch):
    """How many lines a patch adds to each file and takes out of it."""
    found, path, inside = {}, "", False
    for line in patch.splitlines():
        if line.startswith("diff --git a/"):
            # Both names are the same, as an edit never renames a file.
            path, inside = line[len("diff --git a/") :], False
            path = path[: (len(path) - len(" b/")) // 2]
            found[path] = [0, 0]
        elif line.startswith("@@"):
            inside = True
        elif inside and line[:1] in ("+", "-"):
            found[path]["+-".index(line[0])] += 1
    return {path: tuple(n) for path, n in found.items()}


def next_name(repo, name):
    base = re.sub(r"-v\d+$", "", name)
    used = [re.search(r"-v(\d+)$", v.name) for v in versions(repo)]
    return f"{base}-v{max([1, *(int(m[1]) for m in used if m)]) + 1}"


def save_local(g, texts, patch):
    """Copy a project on this computer, put the edits in the copy and read it.

    The folder it came from is only read. What was indexed is written as it was when
    it was indexed, so that the copy is exactly what the analysis was about.
    """
    root = root_for(g.id).resolve()
    name = next_name(g.id, g.name)
    # Python looks up a package by the name of its folder, so that stays the same.
    home = storage() / secrets.token_hex(16)
    target = home / root.name
    target.mkdir(parents=True)
    try:
        copy(root, target, g.sources.keys())
        for path, text in {**g.sources, **g.settings, **texts}.items():
            file = target / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(text, encoding="utf-8")
        new = index(target)
        with db() as conn:
            table(conn)
            origin = rows().get(g.id, (g.id,))[0]
            when = datetime.now(UTC).isoformat()
            conn.execute(
                "insert or replace into versions values(?,?,?,?,?)",
                (new.id, origin, name, when, patch),
            )
    except BaseException:
        shutil.rmtree(home, ignore_errors=True)
        raise
    return new, name


def copy(root, target, indexed):
    """The project's other files, except downloads, media and secrets."""
    size = 0
    for folder, inner, names in os.walk(root):
        here = Path(folder)
        inner[:] = [d for d in inner if d not in SKIP and not (here / d).is_symlink()]
        for name in names:
            file = here / name
            path = file.relative_to(root).as_posix()
            if (
                path in indexed
                or file.is_symlink()
                or not file.is_file()
                or not useful(path)
                or name.startswith(".env")
            ):
                continue
            size += file.stat().st_size
            if size > LARGEST_COPY:
                raise ValueError(
                    "This project is larger than 300 MB, which is too much to copy. "
                    "Download the patch instead."
                )
            (target / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, target / path)


def patch_of(repo):
    """The edits that a saved version was made with."""
    if workspace.get():
        from .store import load

        return load(repo).patch
    with db() as conn:
        table(conn)
        row = conn.execute("select patch from versions where id=?", (repo,)).fetchone()
    return row[0] if row else ""

"""Projects of the hosted copy: who may do what, their versions, and who made them.

A project is one import together with all versions saved from it. Roles belong to the
project, so whoever may open one of its versions may open them all. Every request for
a stored map comes through `opened`, which asks the database each time. That is what
makes a role count for an id that somebody typed in, and ends it as soon as it is taken
away.
"""

import hashlib
import logging
import re
import secrets
import time
from datetime import UTC, datetime
from typing import NamedTuple

from fastapi import HTTPException

from ..indexing.samples import SAMPLES
from .records import Clash, address, records

GUEST = "guest"
RANK = {"viewer": 1, "editor": 2, "owner": 3}
DAY = 86400
# Ids from before accounts: which project, when, and a random end.
EARLIER = re.compile(r"v([0-9a-f]{16})-([0-9a-f]{8})[0-9a-f]{8}")


class Newer(Exception):
    """Somebody saved another version since the one that these edits began from."""

    def __init__(self, newest):
        self.newest = newest


class Opened(NamedTuple):
    id: str
    project: str
    role: str
    name: str
    path: str


def me():
    from ..indexing.store import workspace

    return workspace.get() or GUEST


def signed_in():
    person = me()
    if person == GUEST:
        raise HTTPException(401, "Sign in with GitHub to do this.")
    return person


def when(seconds):
    return datetime.fromtimestamp(seconds, UTC).isoformat()


def digest(secret):
    return hashlib.sha256(secret.encode()).hexdigest()


# Access ----------------------------------------------------------------------


def opened(repo, need="viewer"):
    """The version behind an id, if this person may do this with it.

    An id that exists but is somebody else's gets the same answer as one that does
    not, so nobody can find out which projects there are.
    """
    if repo in SAMPLES:
        if need != "viewer":
            signed_in()
            raise HTTPException(403, "The sample projects belong to everyone.")
        return Opened(repo, repo, "viewer", SAMPLES[repo].name, "")
    person = me()
    found = None
    if person != GUEST and address():
        with records() as db:
            found = db.row(
                "select v.id, v.project, m.role, v.name, v.path from versions v "
                "join members m on m.project=v.project where v.id=? and m.person=?",
                repo,
                person,
            )
    if not found:
        raise KeyError(repo)
    if RANK[found["role"]] < RANK[need]:
        raise HTTPException(
            403,
            f"You are {a(found['role'])} of this project, and this takes {a(need)}. "
            "Ask an owner of the project for access.",
        )
    return Opened(**found)


def a(role):
    return ("a " if role == "viewer" else "an ") + role


def require(repo, need):
    try:
        return opened(repo, need)
    except KeyError as exc:
        raise HTTPException(404, "Repository not indexed") from exc


def may_draft(repo):
    """Trying edits is for editors, and on the samples for everyone."""
    if repo not in SAMPLES:
        require(repo, "editor")


# Listing ---------------------------------------------------------------------


def listing():
    """This person's projects and their versions, by name, then the samples."""
    person, rows = me(), []
    if person != GUEST and address():
        with records() as db:
            rows = db.rows(
                "select v.id, v.name, v.number, v.project, m.role, "
                "coalesce(p.login,'') as maker, j.maker as maker_id, "
                "(select o.id from versions o where o.project=v.project "
                "and o.number=1) as original, "
                "(select count(*) from members c where c.project=v.project) as people "
                "from versions v join members m on m.project=v.project "
                "join projects j on j.id=v.project "
                "left join people p on p.id=j.maker "
                "where m.person=? order by v.name, v.made, v.id",
                person,
            )
    return [
        {
            "id": r["id"],
            "name": r["name"],
            "version_of": "" if r["number"] == 1 else r["original"] or r["project"],
            "role": r["role"],
            "shared_by": "" if r["maker_id"] == person else r["maker"],
            "people": r["people"],
        }
        for r in rows
    ] + [
        {"id": s.id, "name": s.name, "role": "viewer", "sample": True}
        for s in SAMPLES.values()
    ]


def versions(repo):
    """The versions of a project with who made them, oldest first."""
    if repo in SAMPLES:
        return [{"id": repo, "name": SAMPLES[repo].name}]
    project = require(repo, "viewer").project
    with records() as db:
        rows = db.rows(
            "select v.*, coalesce(p.login,'') as login, "
            "coalesce(p.picture,'') as picture from versions v "
            "left join people p on p.id=v.author where v.project=? order by v.number",
            project,
        )
        edits = db.rows(
            "select c.* from changes c join versions v on v.id=c.version "
            "where v.project=? order by c.path",
            project,
        )
    original = next((r["id"] for r in rows if r["number"] == 1), project)
    return [
        {
            "id": r["id"],
            "name": r["name"],
            "version_of": "" if r["number"] == 1 else original,
            "saved": when(r["made"]),
            "by": r["login"],
            "picture": r["picture"],
            "base": r["base_name"],
            "files": [
                {k: e[k] for k in ("path", "added", "removed")}
                for e in edits
                if e["version"] == r["id"]
            ],
        }
        for r in rows
    ]


# Storing ---------------------------------------------------------------------


def place(project, version):
    return f"projects/{project}/{version}.gz"


def erase(paths):
    """Deletes stored maps. Nothing leads to them any more, so a failure can wait."""
    from vercel.blob.sync import delete_blob

    try:
        if paths:
            delete_blob(list(paths))
    except Exception:
        logging.exception("Could not delete stored maps")


def add(graph, source=""):
    """Store an import. A repository that this person owns already is replaced."""
    from ..indexing.store import keep

    person, now = signed_in(), int(time.time())
    earlier, source = None, source and digest(source.lower())[:8]
    if source:
        with records() as db:
            earlier = db.row(
                "select p.id, v.path from projects p "
                "join members m on m.project=p.id "
                "left join versions v on v.project=p.id and v.number=1 "
                "where p.source=? and m.person=? and m.role='owner' order by p.made",
                source,
                person,
            )
    # Drafts in a browser belong to the first half of an id, which therefore stays.
    first = earlier["id"][:8] if earlier else secrets.token_hex(4)
    graph.id = first + secrets.token_hex(4)
    project = earlier["id"] if earlier else graph.id
    path = place(project, graph.id)
    keep(path, graph)
    try:
        with records() as db:
            if earlier and db.hold(project):
                still_owner(db, project)
                old = db.row(
                    "select path from versions where project=? and number=1", project
                )
                db.run("delete from versions where project=? and number=1", project)
            else:
                old, project = None, graph.id
                db.run(
                    "insert into projects values(?,?,?,?,?)",
                    *(project, graph.name, source, person, now),
                )
                db.run(
                    "insert into members values(?,?,'owner',?)", project, person, now
                )
            version(db, graph, project, 1, path, person, now)
    except BaseException:
        erase([path])
        raise
    if old:
        erase([old["path"]])
    return graph


def version(db, graph, project, number, path, person, now, base="", base_name=""):
    db.run(
        "insert into versions values(?,?,?,?,?,?,?,?,?)",
        *(graph.id, project, number, graph.name, path, base, base_name, person, now),
    )


def newest(repo):
    """The version of this project that was saved last."""
    project = require(repo, "viewer").project
    with records() as db:
        return latest(db, project)


def latest(db, project):
    return db.row(
        "select v.*, coalesce(p.login,'') as login from versions v "
        "left join people p on p.id=v.author where v.project=? "
        "order by v.number desc limit 1",
        project,
    )


def save(base, fresh, patch, files, apart=False):
    """Store edits as the next version of a project.

    `base` is the map the edits began from. When there is a newer one, its edits would
    be missing from this version without anybody noticing, so the save is refused
    unless the reader chose to keep a version apart.
    """
    from ..indexing.store import keep

    person = signed_in()
    if base.id in SAMPLES:
        base = own_copy(base)
    found = require(base.id, "editor")
    with records() as db:
        last = latest(db, found.project)
        names = db.rows("select name from versions where project=?", found.project)
    if last["id"] != base.id and not apart:
        raise Newer(last)
    stem = re.sub(r"-v\d+$", "", found.name)
    used = [re.search(r"-v(\d+)$", n["name"]) for n in names]
    count = max([1, *(int(m[1]) for m in used if m)]) + 1
    new = fresh.model_copy(
        update={
            "id": found.project[:8] + secrets.token_hex(4),
            "name": f"{stem}-v{count}",
            "origin": base.origin,
            "version_of": found.project,
            "patch": patch,
        }
    )
    path = place(found.project, new.id)
    keep(path, new)
    now = int(time.time())
    try:
        with records() as db:
            if not db.hold(found.project):
                raise HTTPException(404, "Repository not indexed")
            # The role may have been taken away, or a version saved, in the meantime.
            role = db.row(
                "select role from members where project=? and person=?",
                found.project,
                person,
            )
            if not role or RANK[role["role"]] < RANK["editor"]:
                raise HTTPException(403, "You may no longer edit this project.")
            now_last = latest(db, found.project)
            if now_last["id"] != last["id"]:
                raise Newer(now_last)
            version(
                *(db, new, found.project, last["number"] + 1, path, person, now),
                *(base.id, found.name),
            )
            for file, (added, removed) in files.items():
                db.run(
                    "insert into changes values(?,?,?,?)", new.id, file, added, removed
                )
    except BaseException:
        erase([path])
        raise
    return new


def own_copy(sample):
    """A sample is everybody's, so edits of it go into a project of one's own."""
    return add(sample.model_copy(update={"id": ""}))


def delete(repo):
    """An owner deletes a saved version, or with the original the whole project."""
    found = require(repo, "owner")
    with records() as db:
        db.hold(found.project)
        rows = db.rows(
            "select id, number, path from versions where project=?", found.project
        )
        this = next((r for r in rows if r["id"] == repo), None)
        if not this:
            raise HTTPException(404, "Repository not indexed")
        whole = this["number"] == 1 or len(rows) == 1
        if whole:
            db.run("delete from projects where id=?", found.project)
        else:
            db.run("delete from versions where id=?", repo)
    erase([r["path"] for r in rows] if whole else [this["path"]])


# People and invitations ------------------------------------------------------


def sharing(repo):
    """Who has access to a project, and which invitations are still open."""
    project = require(repo, "owner").project
    with records() as db:
        people = db.rows(
            "select m.person as id, m.role, m.since, coalesce(p.login,'') as login, "
            "coalesce(p.name,'') as name, coalesce(p.picture,'') as picture "
            "from members m left join people p on p.id=m.person "
            "where m.project=? order by case m.role when 'owner' then 0 "
            "when 'editor' then 1 else 2 end, m.since, m.person",
            project,
        )
        open_ones = db.rows(
            "select i.id, i.role, i.expires, coalesce(p.login,'') as by from "
            "invitations i left join people p on p.id=i.maker "
            "where i.project=? and i.used_by='' and i.expires>? order by i.made",
            project,
            int(time.time()),
        )
    return {
        "people": [
            {**p, "since": when(p["since"]), "you": p["id"] == me()} for p in people
        ],
        "invitations": [{**i, "expires": when(i["expires"])} for i in open_ones],
    }


ALONE = "A project needs an owner. Make somebody else an owner first."


def owners(db, project):
    return db.row(
        "select count(*) as n from members where project=? and role='owner'", project
    )["n"]


def change_role(repo, person, role):
    project = require(repo, "owner").project
    with records() as db:
        db.hold(project)
        still_owner(db, project)
        found = member(db, project, person)
        if found["role"] == "owner" and role != "owner" and owners(db, project) == 1:
            raise HTTPException(409, ALONE)
        db.run(
            "update members set role=? where project=? and person=?",
            *(role, project, person),
        )
        if role != "owner":
            withdraw(db, project, person)


def remove_person(repo, person):
    """An owner takes somebody's access away, or a member leaves."""
    project = require(repo, "viewer" if person == me() else "owner").project
    with records() as db:
        db.hold(project)
        if person != me():
            still_owner(db, project)
        found = member(db, project, person)
        if found["role"] == "owner" and owners(db, project) == 1:
            raise HTTPException(409, ALONE)
        db.run("delete from members where project=? and person=?", project, person)
        withdraw(db, project, person)


def still_owner(db, project):
    """The role was read before the project was held, so it is read once more."""
    if member(db, project, me())["role"] != "owner":
        raise HTTPException(403, "You are no longer an owner of this project.")


def member(db, project, person):
    found = db.row(
        "select role from members where project=? and person=?", project, person
    )
    if not found:
        raise HTTPException(404, "This person has no access to the project.")
    return found


def withdraw(db, project, person):
    """Links handed out by somebody who is no longer an owner stop working too."""
    db.run(
        "delete from invitations where project=? and maker=? and used_by=''",
        *(project, person),
    )


def invite(repo, role, days):
    """A link that lets one more person in. Its secret is shown only this once."""
    project = require(repo, "owner").project
    key, secret, now = secrets.token_hex(8), secrets.token_urlsafe(32), int(time.time())
    with records() as db:
        db.hold(project)
        still_owner(db, project)
        db.run(
            "insert into invitations values(?,?,?,?,?,?,?,'')",
            *(key, project, digest(secret), role, me(), now, now + days * DAY),
        )
    return {
        "id": key,
        "secret": secret,
        "role": role,
        "expires": when(now + days * DAY),
    }


def revoke(repo, key):
    project = require(repo, "owner").project
    with records() as db:
        done = db.run(
            "delete from invitations where id=? and project=? and used_by=''",
            *(key, project),
        )
        if not done.rowcount:
            raise HTTPException(404, "That invitation was used or revoked already.")


GONE = (
    "This invitation was used, was revoked or has expired. Ask whoever sent it for a "
    "new one."
)


def invitation(db, secret):
    found = db.row(
        "select i.*, p.name as project_name, coalesce(b.login,'') as by "
        "from invitations i join projects p on p.id=i.project "
        "left join people b on b.id=i.maker "
        "where i.secret=? and i.used_by='' and i.expires>?",
        digest(secret),
        int(time.time()),
    )
    if not found:
        raise HTTPException(410, GONE)
    return found


def look(secret):
    with records() as db:
        found = invitation(db, secret)
    return {
        "project": found["project_name"],
        "role": found["role"],
        "by": found["by"],
        "expires": when(found["expires"]),
    }


def accept(secret):
    """Let the person who is signed in into the project, and use the link up."""
    person = signed_in()
    with records() as db:
        project = invitation(db, secret)["project"]
        db.hold(project)
        # Read again, now that nobody else can use it at the same time.
        found = invitation(db, secret)
        has = db.row(
            "select role from members where project=? and person=?", project, person
        )
        if not has:
            db.run(
                "insert into members values(?,?,?,?)",
                *(project, person, found["role"], int(time.time())),
            )
        elif RANK[has["role"]] < RANK[found["role"]]:
            db.run(
                "update members set role=? where project=? and person=?",
                *(found["role"], project, person),
            )
        # A member who opens a link that gives nothing more leaves it for another.
        if not has or RANK[has["role"]] < RANK[found["role"]]:
            db.run("update invitations set used_by=? where id=?", person, found["id"])
        last = latest(db, project)
    return {"repo": last["id"], "name": last["name"]}


# Projects from before accounts -----------------------------------------------


def earlier(cookie):
    """What the cookie of a browser led to: its folder, and the maps stored there."""
    from vercel.blob.sync import query_blobs

    folder = digest(cookie)
    with records() as db:
        if db.row("select 1 as x from claims where workspace=?", folder):
            return folder, []
    rows = []
    for blob in query_blobs(prefix=folder + "/"):
        _, key, file = blob.pathname.split("/")
        rows.append((key, file.removesuffix(".gz"), blob.pathname))
    return folder, rows


def claim(cookie):
    """Give the projects of a browser to the account that is signed in in it.

    The maps stay where they are stored. The folder is written down as claimed in the
    same transaction, so a second account, or a second click, finds nothing.
    """
    person, now = signed_in(), int(time.time())
    folder, rows = earlier(cookie)
    if not rows:
        return 0
    families = {}
    for key, name, path in rows:
        made = EARLIER.fullmatch(key)
        origin = made[1] if made else key
        saved = int(made[2], 16) if made else 0
        families.setdefault(origin[:8], []).append((saved, key, name, path))
    try:
        with records() as db:
            db.run("insert into claims values(?,?,?)", folder, person, now)
            for family in families.values():
                family.sort()
                original = next((f for f in family if not f[0]), None)
                project = original[1] if original else family[0][1][1:17]
                first_name = re.sub(r"-v\d+$", "", (original or family[0])[2])
                db.run(
                    "insert into projects values(?,?,?,?,?)",
                    # Ids of a GitHub import began with a digest of its address.
                    *(project, first_name, project[:8], person, now),
                )
                db.run(
                    "insert into members values(?,?,'owner',?)", project, person, now
                )
                # Without its original, a saved version keeps a number of its own.
                for number, (saved, key, name, path) in enumerate(
                    family, 1 if original else 2
                ):
                    db.run(
                        "insert into versions values(?,?,?,?,?,?,?,?,?)",
                        *(key, project, number, name, path, "", ""),
                        *(person, saved or now),
                    )
    except Clash:
        return 0
    return len(rows)

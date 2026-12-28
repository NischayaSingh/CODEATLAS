"""Requests about people: the account, invitations and roles."""

import re
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from ..assistant.github_copilot import offered
from . import own_copilot, projects, signin
from .projects import GUEST, me, signed_in

router = APIRouter(prefix="/api")
# The key that a browser had before there were accounts.
COOKIE = "atlas"
KEY = re.compile("[a-f0-9]{64}")


class Person(BaseModel):
    id: str
    login: str
    name: str
    picture: str


class Notice(BaseModel):
    text: str
    good: bool = False
    repo: str = ""


class Session(BaseModel):
    # Whether this site has signing in set up.
    available: bool
    # Whether private repositories can be asked for.
    repositories: bool = False
    person: Person | None = None
    # Whether visitors can be answered by their own GitHub Copilot, and whether this
    # one is: on, expired, or nothing.
    copilot_offered: bool = False
    copilot: str = ""
    # Projects that this browser saved before there were accounts.
    unclaimed: int = 0
    # What they are called. Only somebody who is signed in can take them.
    unclaimed_names: list[str] = []
    notice: Notice | None = None


def cookie(request):
    key = request.cookies.get(COOKIE, "")
    return key if KEY.fullmatch(key) else ""


@router.get("/session")
def session(request: Request, response: Response) -> Session:
    if not signin.available():
        return Session(available=False)
    found = Session(available=True, repositories=bool(signin.installable()))
    found.copilot_offered = offered()
    if me() != GUEST and (person := signin.profile_of(me())):
        found.person = Person(**person)
        found.copilot = own_copilot.state(request.session)
    if notice := request.session.pop("notice", None):
        found.notice = Notice(**notice)
    if key := cookie(request):
        rows = projects.earlier(key)[1]
        found.unclaimed = len(rows)
        if found.person:
            found.unclaimed_names = sorted(name for _, name, _ in rows)[:12]
        if not found.unclaimed:
            # Vercel counts every listing, so ask no more for a browser without any.
            response.delete_cookie(COOKIE)
    return found


class Claimed(BaseModel):
    projects: int


@router.post("/claim")
def claim(request: Request, response: Response) -> Claimed:
    """Give the projects this browser saved before accounts to the one signed in."""
    signed_in()
    key = cookie(request)
    done = projects.claim(key) if key else 0
    if key:
        response.delete_cookie(COOKIE)
    return Claimed(projects=done)


class Member(BaseModel):
    id: str
    login: str
    name: str
    picture: str
    role: str
    since: str
    you: bool


class Invitation(BaseModel):
    id: str
    role: str
    expires: str
    by: str = ""


class Sharing(BaseModel):
    people: list[Member]
    invitations: list[Invitation]


@router.get("/repos/{repo}/sharing")
def sharing(repo: str) -> Sharing:
    return Sharing(**projects.sharing(repo))


class Role(BaseModel):
    role: Literal["owner", "editor", "viewer"]


@router.put("/repos/{repo}/people/{person}", status_code=204)
def change_role(repo: str, person: str, body: Role) -> None:
    projects.change_role(repo, person, body.role)


@router.delete("/repos/{repo}/people/{person}", status_code=204)
def remove_person(repo: str, person: str) -> None:
    projects.remove_person(repo, person)


class Invite(BaseModel):
    role: Literal["editor", "viewer"] = "viewer"
    days: int = Field(7, ge=1, le=30)


class Invited(Invitation):
    # Shown once. Only a digest of it is stored.
    secret: str


@router.post("/repos/{repo}/invitations")
def invite(repo: str, body: Invite) -> Invited:
    return Invited(**projects.invite(repo, body.role, body.days))


@router.delete("/repos/{repo}/invitations/{key}", status_code=204)
def revoke(repo: str, key: str) -> None:
    projects.revoke(repo, key)


class Secret(BaseModel):
    secret: str = Field(max_length=100)


class Look(BaseModel):
    project: str
    role: str
    by: str
    expires: str


def set_up():
    if not signin.available():
        raise HTTPException(503, "Signing in is not set up on this site yet.")


@router.post("/invitations/look")
def look(body: Secret) -> Look:
    """What an invitation is for, before anybody signs in for it."""
    set_up()
    return Look(**projects.look(body.secret))


class Accepted(BaseModel):
    repo: str
    name: str


@router.post("/invitations/accept")
def accept(body: Secret) -> Accepted:
    signed_in()
    return Accepted(**projects.accept(body.secret))

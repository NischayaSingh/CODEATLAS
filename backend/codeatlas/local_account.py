"""Signing in on one's own computer, with the GitHub account that is there already.

There is nothing to lock here: whoever sits at the computer can read its projects anyway.
Signing in says whose GitHub Copilot answers. GitHub's own command, gh, is asked who that
is. Its token is read for each question and never kept. The hosted copy has accounts of
its own, in hosted/.

Turning Copilot on gets what is missing for it first. That can take minutes, so it goes
on beside the page, which asks for the session until it is done.
"""

import json
import subprocess
from threading import Lock, Thread

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .assistant import github_copilot
from .workspace_access import WorkspaceRoute

router = APIRouter(route_class=WorkspaceRoute)
# Held while Copilot is being got ready, and what went wrong the last time.
getting = Lock()
problem = ""


class Owner(BaseModel):
    id: str
    login: str
    name: str
    picture: str = ""


class Session(BaseModel):
    """The same as the hosted copy tells, as far as it means something here."""

    available: bool = True
    local: bool = True
    person: Owner | None = None
    copilot_offered: bool = False
    copilot: str = ""
    # Whether it is being got ready, and why it could not be.
    copilot_getting: bool = False
    copilot_problem: str = ""


@router.get("/session")
def session() -> Session:
    return Session(
        person=github_copilot.here().get("person"),
        copilot_offered=github_copilot.offered(),
        copilot="on" if github_copilot.chosen() and not getting.locked() else "",
        copilot_getting=getting.locked(),
        copilot_problem=problem,
    )


def keep(person, copilot):
    github_copilot.choice().parent.mkdir(parents=True, exist_ok=True)
    github_copilot.choice().write_text(
        json.dumps({"person": person, "copilot": copilot})
    )


def get_ready(person):
    """Turn Copilot on once it is known to work for this account."""
    global problem
    try:
        try:
            if not github_copilot.offered():
                github_copilot.install()
        except Exception as exc:
            problem = f"Copilot could not be downloaded: {str(exc)[:300]}"
            return
        # Somebody may have signed out while it was downloaded.
        if github_copilot.here().get("person") != person:
            return
        try:
            keep(person, True)
            github_copilot.check()
        except Exception as exc:
            # Somebody may have signed out meanwhile.
            if github_copilot.here().get("person") == person:
                keep(person, False)
            reason = str(exc)[:300] or type(exc).__name__
            problem = (
                f"Copilot does not work for @{person['login']}. The account needs a "
                f"Copilot plan with usage left. What went wrong: {reason}"
            )
    finally:
        getting.release()


class Choice(BaseModel):
    copilot: bool = False


@router.post("/session")
def sign_in(body: Choice) -> Session:
    """Use the account of this computer, and its Copilot if that was chosen."""
    global problem
    if body.copilot and getting.locked():
        # A second click waits for the first one.
        return session()
    try:
        found = json.loads(github_copilot.gh("api", "user"))
    except FileNotFoundError as exc:
        raise HTTPException(
            409,
            "GitHub's gh command is not installed. Get it from cli.github.com, run "
            "gh auth login in a terminal, and try again.",
        ) from exc
    except (RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
        raise HTTPException(
            409,
            "No GitHub account is signed in on this computer. Run gh auth login in a "
            "terminal, and try again.",
        ) from exc
    person = Owner(
        id=f"github:{found['id']}",
        login=found["login"],
        name=found.get("name") or found["login"],
        picture=found.get("avatar_url") or "",
    ).model_dump()
    keep(person, False)
    problem = ""
    if body.copilot and getting.acquire(blocking=False):
        Thread(target=get_ready, args=[person], daemon=True).start()
    return session()


@router.delete("/session")
def sign_out() -> Session:
    """Forget the account here. The gh command stays signed in."""
    github_copilot.choice().unlink(missing_ok=True)
    return session()

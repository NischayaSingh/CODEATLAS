"""Signing in on one's own computer, with the GitHub account that is there already.

There is nothing to lock here: whoever sits at the computer can read its projects anyway.
Signing in says whose GitHub Copilot answers. GitHub's own command, gh, is asked who that
is. Its token is read for each question and never kept. The hosted copy has accounts of
its own, in hosted/.
"""

import json
import subprocess

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .assistant import github_copilot
from .workspace_access import WorkspaceRoute

router = APIRouter(route_class=WorkspaceRoute)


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


@router.get("/session")
def session() -> Session:
    return Session(
        person=github_copilot.here().get("person"),
        copilot_offered=github_copilot.offered(),
        copilot="on" if github_copilot.chosen() else "",
    )


class Choice(BaseModel):
    copilot: bool = False


@router.post("/session")
def sign_in(body: Choice) -> Session:
    """Use the account of this computer, and its Copilot if that was chosen."""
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
    )
    kept = {"person": person.model_dump(), "copilot": body.copilot}
    github_copilot.choice().parent.mkdir(parents=True, exist_ok=True)
    github_copilot.choice().write_text(json.dumps(kept))
    return session()


@router.delete("/session")
def sign_out() -> Session:
    """Forget the account here. The gh command stays signed in."""
    github_copilot.choice().unlink(missing_ok=True)
    return session()

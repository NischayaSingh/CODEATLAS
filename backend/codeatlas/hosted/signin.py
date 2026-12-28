"""Signing in with GitHub, through Authlib.

CodeAtlas is registered at GitHub as a GitHub App, which can do two things apart:

- Say who somebody is. That is all signing in asks for: no scope, no e-mail address
  and no repository.
- Read the code of repositories that the person picks on a page of GitHub's own. It is
  asked for when somebody imports a private repository, and never while signing in.

Neither token is stored. The one for signing in is dropped once the name is known, the
one for a repository once its code has arrived. Only who chooses to be answered by their
own GitHub Copilot leaves a token here, and own_copilot.py says how it is kept.
"""

import logging
import os
import re
import secrets
import time

import httpx
from authlib.integrations.base_client import OAuthError
from authlib.integrations.starlette_client import OAuth
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from starlette.concurrency import run_in_threadpool

from ..assistant.github_copilot import offered
from . import own_copilot
from .records import address, records

try:
    # Authlib asks GitHub through this one wherever it is installed, and LiteLLM brings
    # it along. Its errors are not those of httpx.
    import httpx2 as through
except ImportError:
    import httpx as through

# A request that got no answer, whichever of the two sent it.
LOST = (httpx.HTTPError, through.HTTPError)
WEB = "https://github.com"
API = "https://api.github.com"
REPOSITORY = re.compile(r"[\w-]+/[\w.-]+")
router = APIRouter(prefix="/api/auth")
oauth = OAuth()


def secret():
    return os.getenv("CODEATLAS_SESSION_SECRET", "")


def available():
    """Whether whoever runs this site has set up all that signing in needs."""
    if secret() and len(secret()) < 32:
        logging.error("CODEATLAS_SESSION_SECRET is shorter than 32 characters")
        return False
    return bool(
        secret()
        and address()
        and os.getenv("GITHUB_CLIENT_ID")
        and os.getenv("GITHUB_CLIENT_SECRET")
    )


def installable():
    """The name of the GitHub App, when it may be asked to read repositories."""
    return os.getenv("GITHUB_APP_NAME", "") if available() else ""


def github():
    if not available():
        raise HTTPException(503, "Signing in is not set up on this site yet.")
    return oauth.create_client("github") or oauth.register(
        "github",
        client_id=os.environ["GITHUB_CLIENT_ID"],
        client_secret=os.environ["GITHUB_CLIENT_SECRET"],
        authorize_url=WEB + "/login/oauth/authorize",
        access_token_url=WEB + "/login/oauth/access_token",
        api_base_url=API + "/",
        client_kwargs={"code_challenge_method": "S256", "timeout": 20},
    )


def back(request):
    """Where GitHub sends people back to. It accepts only the registered address."""
    host = request.headers.get("host", "")
    local = host.split(":")[0] in ("localhost", "127.0.0.1")
    return f"{'http' if local else 'https'}://{host}/api/auth/callback"


def home(request):
    """The page that was open before. Only what follows the # is ever kept of it."""
    place = request.session.pop("next", "")
    return RedirectResponse("/" + (place if place.startswith("#") else ""), 303)


def tell(request, text, good=False, repo=""):
    """A sentence for the page that opens next."""
    request.session["notice"] = {"text": text, "good": good, "repo": repo}


@router.get("/github")
async def sign_in(request: Request, next: str = "", copilot: bool = False):
    client = github()
    request.session.pop("repository", None)
    request.session["next"] = next[:300]
    # It uses up the plan of the visitor, so a link on another site cannot choose it.
    here = request.headers.get("sec-fetch-site", "same-origin") == "same-origin"
    request.session["with_copilot"] = copilot and here and offered()
    # Without this, GitHub sends whoever is signed in there straight back, and nobody
    # sees which account it was. Whether it asks for the password and the second
    # factor again is up to GitHub, which documents no way to demand it.
    return await client.authorize_redirect(
        request, back(request), prompt="select_account"
    )


@router.get("/repository")
async def read_repository(request: Request, address: str):
    """Ask GitHub for the code of one private repository, for this one import."""
    client = github()
    if not request.session.get("person"):
        raise HTTPException(401, "Sign in with GitHub to do this.")
    if not installable():
        raise HTTPException(503, "Private repositories are not set up on this site.")
    if not REPOSITORY.fullmatch(address):
        raise HTTPException(400, "Enter a GitHub repository")
    request.session["repository"] = address
    request.session["tried"] = False
    return await client.authorize_redirect(request, back(request))


@router.get("/installed")
async def installed(request: Request):
    """GitHub sends people here after they picked the repositories to share."""
    if not request.session.get("repository"):
        return home(request)
    return await github().authorize_redirect(request, back(request))


@router.get("/callback", name="callback")
async def callback(request: Request):
    client = github()
    try:
        token = await client.authorize_access_token(request)
    except (OAuthError, *LOST):
        # Also when somebody pressed Cancel at GitHub, or came with an old address.
        request.session.pop("repository", None)
        tell(request, "GitHub did not confirm the request. Nothing was changed.")
        return home(request)
    repository = request.session.pop("repository", "")
    try:
        profile = (await client.get("user", token=token)).json()
        person = f"github:{int(profile['id'])}"
    except (*LOST, KeyError, ValueError, TypeError):
        tell(request, "GitHub did not say who you are. Try again.")
        return home(request)
    if repository:
        return await bring(request, repository, token["access_token"], person)
    place = request.session.get("next", "")
    with_copilot = request.session.get("with_copilot")
    # Nothing from before signing in stays valid afterwards.
    await run_in_threadpool(own_copilot.drop, request.session)
    request.session.clear()
    request.session.update(person=person, next=place, since=int(time.time()))
    if with_copilot:
        own_copilot.keep(request.session, token)
    await run_in_threadpool(remember, person, profile)
    return home(request)


def remember(person, profile):
    login = str(profile.get("login") or "")[:100]
    name = str(profile.get("name") or login)[:100]
    picture = str(profile.get("avatar_url") or "")
    if not picture.startswith("https://avatars.githubusercontent.com/"):
        picture = ""
    with records() as db:
        db.run(
            "insert into people values(?,?,?,?,?) on conflict(id) do update set "
            "login=excluded.login, name=excluded.name, picture=excluded.picture, "
            "seen=excluded.seen",
            *(person, login, name, picture[:300], int(time.time())),
        )


async def bring(request, repository, token, person):
    """Import a private repository with a token that is then thrown away."""
    from .imports import private

    if person != request.session.get("person"):
        tell(
            request,
            "GitHub is signed in as somebody else than CodeAtlas. Sign out of one "
            "of them and try again.",
        )
        return home(request)
    try:
        job = await run_in_threadpool(private, repository, token)
    except HTTPException as exc:
        if exc.status_code == 404 and not request.session.get("tried"):
            # CodeAtlas may not read it yet: GitHub asks which ones it may.
            request.session.update(repository=repository, tried=True)
            state = secrets.token_urlsafe(16)
            page = f"{WEB}/apps/{installable()}/installations/new?state={state}"
            return RedirectResponse(page, 303)
        tell(request, f"{repository} was not added. {exc.detail}")
        return home(request)
    except LOST:
        tell(request, f"{repository} was not added. The download from GitHub failed.")
        return home(request)
    tell(request, f"{repository} is here, for you only.", True, job.repo)
    return home(request)


@router.post("/out", status_code=204)
def sign_out(request: Request) -> None:
    if available():
        own_copilot.drop(request.session)
    request.session.clear()


@router.post("/copilot/out", status_code=204)
def leave_copilot(request: Request) -> None:
    """Stay signed in, and be answered by rules again."""
    if available():
        own_copilot.drop(request.session)


def who(request):
    """The account of a request, from the signed cookie."""
    person = request.session.get("person", "") if available() else ""
    return person or "guest"


def profile_of(person):
    with records() as db:
        return db.row("select id, login, name, picture from people where id=?", person)

"""The permission to ask a visitor's own GitHub Copilot.

GitHub gives a token for it when somebody signs in and chooses to use their Copilot. The
database never gets that token. It travels in the visitor's own cookie, locked with a
key that only this server has, so neither the cookie nor the server alone can use it.
Signing out takes it back at GitHub.
"""

import hmac
import json
import logging
import os
import time
from base64 import urlsafe_b64encode

import httpx
from cryptography.fernet import Fernet, InvalidToken


def lock():
    # Not the key that signs the cookie, although both come from the one secret.
    secret = os.environ["CODEATLAS_SESSION_SECRET"].encode()
    return Fernet(urlsafe_b64encode(hmac.digest(secret, b"copilot token", "sha256")))


def keep(session, token):
    lasts = int(token.get("expires_in") or 0)
    kept = [token["access_token"], int(time.time()) + lasts if lasts else 0]
    session["copilot"] = lock().encrypt(json.dumps(kept).encode()).decode()


def opened(session):
    """The token, and whether it still counts."""
    try:
        token, ends = json.loads(lock().decrypt(session["copilot"]))
    except (KeyError, InvalidToken):
        return "", False
    # One that ends while Copilot is thinking is of no use either.
    return token, not ends or time.time() < ends - 120


def token(session):
    found, good = opened(session)
    return found if good else ""


def state(session):
    """on, expired, or nothing when this visitor does not use their Copilot."""
    found, good = opened(session)
    return ("on" if good else "expired") if found else ""


def drop(session):
    """Forget the token, and have GitHub refuse it from now on."""
    found, good = opened(session)
    session.pop("copilot", None)
    if not good:
        return
    app = os.environ["GITHUB_CLIENT_ID"]
    try:
        httpx.request(
            "DELETE",
            f"https://api.github.com/applications/{app}/token",
            auth=(app, os.environ["GITHUB_CLIENT_SECRET"]),
            json={"access_token": found},
            timeout=10,
        ).raise_for_status()
    except httpx.HTTPError as exc:
        logging.warning("GitHub did not take a token back: %s", type(exc).__name__)

"""Visitors of the hosted copy who are answered by their own GitHub Copilot."""

import json
import sys
import time
from base64 import b64decode
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from test_github_copilot import copilot
from test_hosted import hosted, stranger

from codeatlas.assistant import github_copilot
from codeatlas.hosted import own_copilot, records

__all__ = ["hosted", "copilot"]  # the fixtures

SHOP = "sample-shop"
PLAIN = "How is the total worked out?"


@pytest.fixture(autouse=True)
def site(hosted, copilot, monkeypatch, tmp_path):
    """The hosted copy with no model of its own. What GitHub is told is recorded."""
    monkeypatch.delenv("CODEATLAS_MODEL")
    # Answers are kept, and one from an earlier run would hide who gave it.
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "answers"))
    monkeypatch.setattr(github_copilot, "fetch", lambda: None)
    hosted.taken_back = []

    def request(method, url, **more):
        hosted.taken_back.append((method, url, more["json"]["access_token"]))
        return httpx.Response(204, request=httpx.Request(method, url))

    monkeypatch.setattr(own_copilot.httpx, "request", request)
    return hosted


def signed_in(hosted, login, client=None, copilot=True, **headers):
    client = client or stranger(hosted)
    asked = client.get(
        "/api/auth/github",
        params={"copilot": copilot},
        headers=headers,
        follow_redirects=False,
    )
    state = parse_qs(urlsplit(asked.headers["location"]).query)["state"][0]
    client.get(
        "/api/auth/callback",
        params={"code": login, "state": state},
        follow_redirects=False,
    )
    assert client.get("/api/session").json()["person"]["login"] == login
    return client


def state(client):
    return client.get("/api/session").json()["copilot"]


def state_of(client):
    """The model that the page would name."""
    return client.get("/api/drafts/assistant").json()["model"]


def ask(client, question=PLAIN):
    reply = client.post("/api/ai/ask", json={"repo": SHOP, "question": question})
    assert reply.status_code == 200, reply.text
    return reply.json()


def reads_the_total(prompt, use):
    found = use("search_symbols", query="calculate_total")[0]["id"]
    return f"[[node:{found}]] adds up the lines, then the tax."


def test_each_visitor_is_answered_by_their_own_copilot(site, copilot, monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "the token of this site")
    copilot.script = reads_the_total
    ann, bob = signed_in(site, "ann"), signed_in(site, "bob")
    for client, login in ((ann, "ann"), (bob, "bob")):
        told = client.get("/api/drafts/assistant").json()
        assert told["model"] == "GitHub Copilot"
        # Another question for each, or the second would get the answer of the first.
        a = ask(client, f"{PLAIN} asks {login}")
        assert a["mode"] == "model" and "adds up the lines" in a["answer_md"]
        assert copilot.account == {"token": login, "use_logged_in_user": False}
    # It sees none of the server's secrets, and its files are gone.
    given = json.dumps(copilot.runtime.env)
    for secret in ("the token of this site", "for these tests only", "test-value"):
        assert secret not in given
    assert not Path(copilot.runtime.home).exists()


def test_without_that_choice_rules_answer_and_nothing_is_sent(site, copilot):
    for client in (stranger(site), signed_in(site, "ann", copilot=False)):
        assert client.get("/api/session").json()["copilot_offered"]
        assert state(client) == ""
        assert client.get("/api/drafts/assistant").json()["model"] == ""
        a = ask(client)
        assert (a["mode"], a["note"]) == ("offline", "")
    assert not copilot.sessions


def test_the_token_is_kept_in_the_cookie_only_and_locked(site):
    ann = signed_in(site, "ann-and-her-token")
    cookie = ann.cookies["codeatlas"]
    session = json.loads(b64decode(cookie.split(".")[0] + "=="))
    assert session["copilot"] and "ann-and-her-token" not in str(session)
    with records.records() as db:
        people = db.rows("select * from people")
    assert session["copilot"] not in str(people)


def test_signing_out_and_leaving_take_the_token_back(site, copilot):
    ann = signed_in(site, "ann")
    assert ann.post("/api/auth/copilot/out").status_code == 204
    session = ann.get("/api/session").json()
    assert session["person"]["login"] == "ann" and session["copilot"] == ""
    bob = signed_in(site, "bob")
    assert bob.post("/api/auth/out").status_code == 204
    assert ask(bob)["mode"] == "offline" and not copilot.sessions
    address = "https://api.github.com/applications/test-app/token"
    assert site.taken_back == [
        ("DELETE", address, "ann"),
        ("DELETE", address, "bob"),
    ]


def test_an_old_token_is_not_used(site, copilot, monkeypatch):
    kept = own_copilot.keep
    monkeypatch.setattr(
        own_copilot, "keep", lambda s, t: kept(s, {**t, "expires_in": 28800})
    )
    ann = signed_in(site, "ann")
    assert state(ann) == "on"
    now = time.time()
    monkeypatch.setattr(own_copilot.time, "time", lambda: now + 28800)
    assert state(ann) == "expired"
    assert ask(ann)["mode"] == "offline" and not copilot.sessions


def test_another_site_cannot_switch_it_on(site):
    ann = signed_in(site, "ann", **{"sec-fetch-site": "cross-site"})
    assert state(ann) == ""


def test_a_silent_copilot_is_explained(site, copilot):
    def script(prompt, use):
        raise RuntimeError("402")

    copilot.script = script
    a = ask(signed_in(site, "ann"))
    assert a["mode"] == "offline" and a["answer_md"]
    assert "needs a Copilot plan" in a["note"]


def test_an_edit_is_explained_by_the_visitors_copilot(site, copilot):
    ann = signed_in(site, "ann")
    where = {"repo": SHOP, "path": "shop/pricing.py"}
    text = ann.get("/api/source", params=where).json()["text"]
    file = {
        "path": where["path"],
        "text": text.replace("TAX_RATE = 0.2", "TAX_RATE = 0.3"),
    }
    copilot.script = lambda rows, use: json.dumps(
        [{"text": "`TAX_RATE` has another value.", "cites": [1]}]
    )
    body = {"repo": SHOP, "files": [file]}
    assert ann.post("/api/drafts/explain", json=body).json()["mode"] == "offline"
    assert not copilot.sessions
    body |= {"consent": True, "to": "GitHub Copilot"}
    told = ann.post("/api/drafts/explain", json=body).json()
    assert (told["mode"], told["model"]) == ("model", "GitHub Copilot")
    assert copilot.account["token"] == "ann"


def test_code_meant_for_ones_own_copilot_never_goes_to_the_sites_model(
    site, copilot, monkeypatch
):
    def never(*_, **__):
        raise AssertionError("The model of the site was asked")

    monkeypatch.setitem(sys.modules, "litellm", SimpleNamespace(completion=never))
    monkeypatch.setenv("CODEATLAS_MODEL", "groq/some-model")
    ann = signed_in(site, "ann")
    where = {"repo": SHOP, "path": "shop/pricing.py"}
    text = ann.get("/api/source", params=where).json()["text"]
    file = {"path": where["path"], "text": text.replace("0.2", "0.3")}
    body = {"repo": SHOP, "files": [file], "consent": True, "to": state_of(ann)}
    assert body["to"] == "GitHub Copilot"
    # The page still shows Copilot, but she signed out in another tab.
    assert ann.post("/api/auth/out").status_code == 204
    assert state_of(ann) == "groq/some-model"
    for path in ("explain", "detect"):
        reply = ann.post("/api/drafts/" + path, json=body)
        assert reply.status_code == 409, reply.text
        assert "groq/some-model would answer now" in reply.json()["detail"]
    assert not copilot.sessions

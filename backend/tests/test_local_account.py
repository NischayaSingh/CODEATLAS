"""Signing in on one's own computer, with a stand-in for GitHub's gh command."""

import json
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from test_github_copilot import SHOP, copilot

from codeatlas import local_account
from codeatlas.api import app
from codeatlas.assistant import github_copilot
from codeatlas.assistant.copilot import Question, ask
from codeatlas.indexing.engine import index

__all__ = ["copilot"]  # the fixture
ANN = {"id": 7, "login": "ann", "name": None, "avatar_url": "https://example.com/a"}


@pytest.fixture
def client(copilot, monkeypatch, tmp_path):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("CODEATLAS_ENABLE_WORKSPACE", "1")
    monkeypatch.delenv("CODEATLAS_MODEL")
    says = {"api user": json.dumps(ANN), "auth token": "ann-token"}

    def run(command, **_):
        said = says.get(" ".join(command[1:]))
        return SimpleNamespace(returncode=said is None, stdout=said, stderr="no")

    monkeypatch.setattr(github_copilot.subprocess, "run", run)
    client = TestClient(app)
    client.says = says
    return client


def turn_on(client):
    """Press the button, and look again until it is done, as the page does."""
    session = client.post("/session", json={"copilot": True}).json()
    for _ in range(200):
        if not session["copilot_getting"]:
            break
        time.sleep(0.01)
        session = client.get("/session").json()
    return session


def test_the_copilot_of_this_computer_answers_after_signing_in(client, copilot):
    shop = index(SHOP, persist=False)
    question = Question(repo=shop.id, question="How is the total worked out?")
    before = client.get("/session").json()
    assert before["local"] and before["person"] is None and before["copilot"] == ""
    assert ask(shop, question).mode == "offline"
    signed_in = turn_on(client)
    assert (signed_in["person"]["name"], signed_in["copilot"]) == ("ann", "on")
    assert client.get("/drafts/assistant").json()["model"] == "GitHub Copilot"

    def script(prompt, use):
        found = use("search_symbols", query="calculate_total")[0]["id"]
        return f"[[node:{found}]] adds up the lines."

    copilot.script = script
    assert ask(shop, question).mode == "model"
    assert copilot.account == {"token": "ann-token", "use_logged_in_user": False}
    assert "ann-token" not in github_copilot.choice().read_text()


def test_what_is_missing_is_fetched_first(client, monkeypatch):
    there = []
    monkeypatch.setattr(github_copilot, "offered", lambda: bool(there))
    monkeypatch.setattr(github_copilot.shutil, "which", lambda _: "/bin/uv")
    ran = []

    def run(command, **_):
        if command[0] == "gh":
            said = client.says[" ".join(command[1:])]
            return SimpleNamespace(returncode=0, stdout=said, stderr="")
        ran.append(command[1:])
        there.append(True)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(github_copilot.subprocess, "run", run)
    assert client.get("/session").json()["copilot_offered"] is False
    assert turn_on(client)["copilot"] == "on"
    sdk, program = ran
    assert sdk[:2] == ["pip", "install"]
    assert sdk[-1].startswith("microsoft-copilot-sdk>=")
    assert program == ["-m", "copilot", "download-runtime"]


def test_a_second_click_waits_for_the_first(client):
    with local_account.getting:
        assert client.post("/session", json={"copilot": True}).json()["person"] is None
    # Nothing was begun or changed by it.
    assert not github_copilot.choice().exists()


def test_it_says_why_copilot_stays_off(client, copilot, monkeypatch):
    copilot.works = False
    refused = turn_on(client)
    assert refused["copilot"] == "" and "no answer" in refused["copilot_problem"]
    assert "@ann" in refused["copilot_problem"]
    # Signed in all the same, and the next try starts afresh.
    assert refused["person"]["login"] == "ann"
    copilot.works = True
    assert turn_on(client)["copilot_problem"] == ""

    def fails():
        raise RuntimeError("no connection")

    monkeypatch.setattr(github_copilot, "offered", lambda: False)
    monkeypatch.setattr(github_copilot, "install", fails)
    failed = turn_on(client)
    assert failed["copilot"] == ""
    assert "could not be downloaded: no connection" in failed["copilot_problem"]


def test_it_can_be_turned_off_and_signed_out(client, monkeypatch):
    turn_on(client)
    # Off counts for more than how CodeAtlas was started.
    monkeypatch.setenv("CODEATLAS_MODEL", "copilot/gpt-5")
    assert github_copilot.model() == "copilot/gpt-5"
    off = client.post("/session", json={"copilot": False}).json()
    assert off["person"]["login"] == "ann" and off["copilot"] == ""
    monkeypatch.delenv("CODEATLAS_MODEL")
    assert client.delete("/session").json()["person"] is None
    assert not github_copilot.choice().exists()


def test_without_an_account_it_says_what_to_do(client):
    client.says.clear()
    reply = client.post("/session", json={"copilot": True})
    assert reply.status_code == 409 and "gh auth login" in reply.json()["detail"]
    assert client.get("/session").json()["person"] is None


def test_other_websites_and_open_servers_cannot_use_it(client, monkeypatch):
    evil = {"origin": "https://evil.example"}
    body = {"copilot": True}
    assert client.post("/session", json=body, headers=evil).status_code == 403
    monkeypatch.delenv("CODEATLAS_ENABLE_WORKSPACE")
    assert client.get("/session").status_code == 403
    assert client.post("/session", json=body).status_code == 403

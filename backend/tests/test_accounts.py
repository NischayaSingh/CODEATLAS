"""Who may do what in the hosted copy: two accounts, a signed-out browser, and roles."""

import re
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from test_hosted import hosted, names, redeployed, stranger, visitor, zipped

from codeatlas.api import app as backend
from codeatlas.hosted import projects, records, signin
from codeatlas.indexing import samples, store
from codeatlas.indexing.engine import index

__all__ = ["hosted"]  # the fixture

CODE = {
    "shop/a.py": "def one(n):\n    return n\n",
    "shop/b.py": "from a import one\n\n\ndef two():\n    return one(1)\n",
    "shop/record.cpy": "       01 RECORD.\n          05 AMOUNT PIC 9(5).\n",
}


def upload(client, files=CODE, name="shop.zip"):
    reply = client.post("/api/repos/upload", files={"file": (name, zipped(files))})
    assert reply.status_code == 200, reply.text
    return reply.json()["repo"]


def edit(repo, path="a.py", text="def one(n):\n    return n + 1\n", **more):
    return {"repo": repo, "files": [{"path": path, "text": text}], **more}


def invited(owner, repo, guest, role="viewer"):
    link = owner.post(f"/api/repos/{repo}/invitations", json={"role": role}).json()
    reply = guest.post("/api/invitations/accept", json={"secret": link["secret"]})
    assert reply.status_code == 200, reply.text
    return reply.json()


def person(client):
    return client.get("/api/session").json()["person"]["id"]


# Every request that names a project --------------------------------------------


def requests(hosted, repo):
    """Each operation of the API that takes a project, filled in for this one."""
    known = {
        "predicted": {},
        "path": "a.py",
        "line": 1,
        "from": "function:py:a.py#a.one",
        "to": "function:py:b.py#b.two",
        "key": "function:py:a.py#a.one",
        "node_id": "function:py:a.py#a.one",
        "mode": "cfg",
        "name": "complexity",
        "sha": "a" * 40,
        "base": "a" * 40,
        "head": "b" * 40,
        "person": "github:1",
        "question": "What is this?",
        "format": "json",
        "address": "acme/shop",
        "domain": "none",
        "ids": ["function:py:a.py#a.one"],
        "files": [{"path": "a.py", "text": "x = 1\n"}],
        "original": "",
        "text": "x = 1\n",
        "role": "viewer",
    }
    for app, prefix in ((backend, "/api"), (hosted.app, "")):
        api = app.openapi()
        for address, methods in api["paths"].items():
            for method, about in methods.items():
                query, url, takes = {}, address, False
                for p in about.get("parameters", []):
                    if p["name"] == "repo":
                        takes = True
                    value = repo if p["name"] == "repo" else known.get(p["name"])
                    if p["in"] == "path":
                        url = url.replace("{" + p["name"] + "}", str(value))
                    elif p.get("required") or p["name"] == "repo":
                        assert value is not None, (address, p["name"])
                        query[p["name"]] = value
                body = None
                content = about.get("requestBody", {}).get("content", {})
                if "application/json" in content:
                    name = content["application/json"]["schema"]["$ref"].split("/")[-1]
                    schema = api["components"]["schemas"][name]
                    fields = schema.get("properties", {})
                    takes = takes or "repo" in fields
                    body = {
                        f: repo if f == "repo" else known[f]
                        for f in fields
                        if f == "repo" or f in known and f not in ("base", "head")
                    }
                yield takes, method, prefix + address, prefix + url, query, body


# These name no project. A new one has to be thought about before it is listed here.
WITHOUT_PROJECT = {
    "/api/health",
    "/api/eval/trust",
    "/api/jobs/{key}",
    "/api/repos",
    "/api/repos/upload",
    "/api/repos/sample",
    "/api/samples",
    "/api/drafts/assistant",
    "/api/session",
    "/api/claim",
    "/api/auth/github",
    "/api/auth/repository",
    "/api/auth/installed",
    "/api/auth/callback",
    "/api/auth/out",
    "/api/auth/copilot/out",
    "/api/uploads/{upload}/{number}",
    "/api/uploads/{upload}",
    "/api/invitations/look",
    "/api/invitations/accept",
}


def test_no_request_gets_at_a_project_by_its_id(hosted):
    mine, other, out = visitor(hosted), visitor(hosted), stranger(hosted)
    repo = upload(mine)
    before = dict(hosted.stored)
    answered, seen = set(), set()
    for takes, method, address, url, query, body in requests(hosted, repo):
        if not takes:
            assert address in WITHOUT_PROJECT, address
            continue
        seen.add(address)
        for client in (other, out):
            reply = client.request(method, url, params=query, json=body)
            assert reply.status_code in (401, 403, 404), (method, url, reply.text)
            assert "return n" not in reply.text
        if method == "get":
            reply = mine.request(method, url, params=query, json=body)
            if reply.status_code == 200:
                answered.add(address)
    assert hosted.stored == before and names(mine) == ["shop"]
    # The requests were right, or refusing them would prove nothing.
    assert len(answered) >= 15 and "/api/repos/{repo}/graph" in answered
    assert {
        "/api/source",
        "/api/report",
        "/api/impact",
        "/api/export",
        "/api/ai/ask",
        "/api/repos/{repo}/versions",
        "/api/repos/{repo}/fingerprints",
        "/api/repos/{repo}/patch",
        "/api/drafts/save",
    } <= seen


def test_a_made_up_id_is_answered_like_a_private_one(hosted):
    mine, other = visitor(hosted), visitor(hosted)
    repo = upload(mine)
    for path in ("/api/repos/{}/graph", "/api/source?path=a.py&repo={}"):
        real, none = other.get(path.format(repo)), other.get(path.format("0" * 16))
        assert (real.status_code, real.text) == (none.status_code, none.text)


def test_live_connections_are_refused(hosted):
    client = visitor(hosted)
    repo = upload(client)
    for path in ("room", "repos", "jobs"):
        with (
            pytest.raises(Exception),
            client.websocket_connect(f"/api/ws/{path}/{repo}"),
        ):
            pass


# Signed out ------------------------------------------------------------------


def test_samples_are_open_to_everyone_and_edits_of_them_are_not_kept(hosted):
    out = stranger(hosted)
    listed = {s["id"]: s for s in out.get("/api/samples").json()}
    assert {"COBOL and JCL", "FORTRAN", "Java", "Python"} <= {
        s["language"] for s in listed.values()
    }
    assert {r["id"] for r in out.get("/api/repos").json()} == set(listed)
    for key in listed:
        if not samples.SAMPLES[key].large:
            assert out.get(f"/api/repos/{key}/graph").json()["nodes"], key
    where = {"repo": "sample-shop", "path": "shop/pricing.py"}
    text = out.get("/api/source", params=where).json()["text"]
    asked = edit("sample-shop", "shop/pricing.py", text.replace("0.2", "0.3"))
    found = out.post("/api/drafts/analyze", json=asked)
    assert found.status_code == 200 and found.json()["files"]
    assert "+TAX_RATE" in out.post("/api/drafts/patch", json=asked).text
    before = dict(hosted.stored)
    assert out.post("/api/drafts/save", json=asked).status_code == 401
    file = {"file": ("shop.zip", zipped(CODE))}
    assert out.post("/api/repos/upload", files=file).status_code == 401
    assert out.put(f"/api/uploads/{'ab' * 16}/0", content=b"x").status_code == 401
    github = {"url": "https://github.com/acme/shop"}
    assert out.post("/api/repos", json=github).status_code == 401
    assert out.post("/api/repos/sample").status_code == 401
    for path in ("sharing", "invitations"):
        method = "GET" if path == "sharing" else "POST"
        reply = out.request(method, f"/api/repos/sample-shop/{path}", json={})
        assert reply.status_code == 401
    assert out.delete("/api/repos/sample-shop").status_code == 401
    assert hosted.stored == before


def test_an_edited_sample_is_saved_as_a_project_of_ones_own(hosted):
    mine, other = visitor(hosted), visitor(hosted)
    where = {"repo": "sample-shop", "path": "shop/pricing.py"}
    text = mine.get("/api/source", params=where).json()["text"]
    asked = edit("sample-shop", "shop/pricing.py", text.replace("0.2", "0.3"))
    new = mine.post("/api/drafts/save", json=asked).json()
    assert sorted(names(mine)) == ["sample-shop", "sample-shop-v2"]
    assert names(other) == []
    changed = mine.get("/api/source", params={**where, "repo": new["id"]}).json()
    assert "TAX_RATE = 0.3" in changed["text"]
    # The sample itself is as it was, also for whoever changed it.
    assert mine.get("/api/source", params=where).json()["text"] == text
    assert mine.delete("/api/repos/sample-shop").status_code == 403


def test_a_large_sample_is_read_once_for_all_servers(hosted, monkeypatch):
    small = samples.SAMPLES["sample-tutorial"]
    monkeypatch.setitem(samples.SAMPLES, small.id, small._replace(large=True))
    first = stranger(hosted).get("/api/repos/sample-tutorial/graph").json()
    (kept,) = hosted.stored
    assert kept.startswith("samples/sample-tutorial-")
    redeployed(hosted)
    monkeypatch.setattr(samples, "read", None)
    assert stranger(hosted).get("/api/repos/sample-tutorial/graph").json() == first


def test_without_settings_the_samples_still_work(hosted, monkeypatch):
    for name in ("DATABASE_URL", "CODEATLAS_SESSION_SECRET", "GITHUB_CLIENT_ID"):
        monkeypatch.delenv(name)
    redeployed(hosted)
    out = stranger(hosted)
    assert out.get("/api/session").json()["available"] is False
    assert out.get("/api/repos/sample-payroll/graph").status_code == 200
    assert out.get("/api/repos/0123456789abcdef/graph").status_code == 404
    assert out.get("/api/auth/github").status_code == 503
    assert out.post("/api/repos/sample").status_code == 401
    look = out.post("/api/invitations/look", json={"secret": "x"})
    assert look.status_code == 503


# Signing in ------------------------------------------------------------------


def test_signing_in_cannot_be_forged_or_sent_from_another_site(hosted):
    client = stranger(hosted)
    forged = {"code": "mallory", "state": "made-up"}
    client.get("/api/auth/callback", params=forged, follow_redirects=False)
    session = client.get("/api/session").json()
    assert session["person"] is None and "did not confirm" in session["notice"]["text"]
    # The sentence is said once.
    assert client.get("/api/session").json()["notice"] is None
    client.cookies.set("codeatlas", "eyJwZXJzb24iOiAiZ2l0aHViOjEifQ==.x.y")
    assert client.get("/api/session").json()["person"] is None
    mine = visitor(hosted)
    repo = upload(mine)
    evil = {"origin": "https://evil.example"}
    assert mine.delete(f"/api/repos/{repo}", headers=evil).status_code == 403
    here = {"origin": "https://codeatlas.example"}
    assert mine.delete(f"/api/repos/{repo}", headers=here).status_code == 204


def test_a_lost_connection_to_github_is_explained(hosted, monkeypatch):
    async def lost(_, request):
        raise signin.through.ConnectError("No answer", request=request)

    transport = signin.through.AsyncHTTPTransport
    monkeypatch.setattr(transport, "handle_async_request", lost)
    client = stranger(hosted)
    asked = client.get("/api/auth/github", follow_redirects=False)
    state = parse_qs(urlsplit(asked.headers["location"]).query)["state"][0]
    back = {"code": "ann", "state": state}
    reply = client.get("/api/auth/callback", params=back, follow_redirects=False)
    assert reply.status_code == 303
    session = client.get("/api/session").json()
    assert session["person"] is None and "did not confirm" in session["notice"]["text"]


def test_github_asks_which_account_it_is(hosted):
    """Else whoever is signed in at GitHub is sent back without seeing anything."""
    asked = stranger(hosted).get("/api/auth/github", follow_redirects=False)
    query = parse_qs(urlsplit(asked.headers["location"]).query)
    assert query["prompt"] == ["select_account"]


def test_signing_in_returns_to_the_page_it_began_on(hosted):
    for place, lands in (
        ("#home", "/#home"),
        ("https://evil.example", "/"),
        ("//evil.example", "/"),
    ):
        client = stranger(hosted)
        asked = client.get(
            "/api/auth/github", params={"next": place}, follow_redirects=False
        )
        state = parse_qs(urlsplit(asked.headers["location"]).query)["state"][0]
        reply = client.get(
            "/api/auth/callback",
            params={"code": "ann", "state": state},
            follow_redirects=False,
        )
        assert reply.headers["location"] == lands


def test_the_cookie_is_out_of_reach_and_signing_out_ends_it(hosted):
    client = visitor(hosted)
    asked = client.get("/api/auth/github", follow_redirects=False)
    cookie = asked.headers["set-cookie"].lower()
    assert all(x in cookie for x in ("httponly", "secure", "samesite=lax"))
    repo = upload(client)
    assert client.post("/api/auth/out").status_code == 204
    assert client.get("/api/session").json()["person"] is None
    assert client.get(f"/api/repos/{repo}/graph").status_code == 404


def test_a_private_repository_is_asked_for_apart(hosted, monkeypatch):
    client = visitor(hosted, "ann")
    allowed, sent = [], []

    class Reply:
        def __init__(self, url, headers):
            sent.append((url, headers))
            found = url.startswith("https://api.github.com") and allowed
            self.status_code = 200 if found else 404

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def iter_bytes(self):
            return iter([zipped({"acme-vault-1/a.py": "def one(): pass\n"})])

    monkeypatch.setattr(
        httpx, "stream", lambda _, url, headers=None, **k: Reply(url, headers)
    )
    link = {"url": "https://github.com/acme/vault"}
    refused = client.post("/api/repos", json=link)
    assert refused.status_code == 400
    assert refused.json()["detail"]["repository"] == "acme/vault"
    # Without a token: signing in gave none that could be used here.
    assert sent[-1][1] is None

    def through_github(start, login="ann"):
        asked = client.get(start, follow_redirects=False)
        query = parse_qs(urlsplit(asked.headers["location"]).query)
        return client.get(
            "/api/auth/callback",
            params={"code": login, "state": query["state"][0]},
            follow_redirects=False,
        )

    start = "/api/auth/repository?address=acme/vault"
    # Not shared with CodeAtlas yet, so GitHub asks which repositories may be read.
    page = through_github(start).headers["location"]
    assert page.startswith("https://github.com/apps/test-atlas/installations/new")
    allowed.append(True)
    assert through_github("/api/auth/installed").headers["location"] == "/"
    notice = client.get("/api/session").json()["notice"]
    assert notice["good"] and names(client) == ["vault"]
    assert sent[-1][1] == {"Authorization": "Bearer ann"}
    # The token is neither in the cookie nor in anything stored.
    with records.records() as db:
        kept = [db.rows(f"select * from {t}") for t in ("people", "projects")]
    assert "Bearer" not in str(kept) and "access_token" not in str(client.cookies)
    # Somebody else at GitHub does not bring their code into this account.
    through_github(start, "bob")
    assert "somebody else" in client.get("/api/session").json()["notice"]["text"]
    assert names(client) == ["vault"]
    out = stranger(hosted)
    assert out.get(start, follow_redirects=False).status_code == 401


# Roles -----------------------------------------------------------------------


def test_what_each_role_may_do(hosted):
    owner, editor, viewer = visitor(hosted), visitor(hosted), visitor(hosted)
    repo = upload(owner)
    invited(owner, repo, editor, "editor")
    invited(owner, repo, viewer)
    shared = next(r for r in viewer.get("/api/repos").json() if r["id"] == repo)
    assert (shared["role"], shared["people"]) == ("viewer", 3)
    assert shared["shared_by"].startswith("user")
    source = f"/api/source?repo={repo}&path=a.py"
    report = {"repo": repo, "ids": ["function:py:a.py#a.one"]}
    for client in (owner, editor, viewer):
        assert client.get(source).status_code == 200
        assert client.post("/api/report", json=report).status_code == 200
        export = {"repo": repo, "format": "json"}
        assert client.post("/api/export", json=export).status_code == 200
        assert client.get(f"/api/repos/{repo}/versions").status_code == 200
    before = dict(hosted.stored)
    for path in ("analyze", "patch", "save", "explain", "detect"):
        reply = viewer.post("/api/drafts/" + path, json=edit(repo))
        assert reply.status_code == 403 and "a viewer" in reply.json()["detail"]
    for how in ("merge", "apart"):
        asked = edit(repo, how=how)
        assert viewer.post("/api/drafts/save", json=asked).status_code == 403
    assert hosted.stored == before
    assert editor.post("/api/drafts/analyze", json=edit(repo)).status_code == 200
    new = editor.post("/api/drafts/save", json=edit(repo)).json()["id"]
    # A version belongs to its project, so the same people may open it.
    assert viewer.get(f"/api/repos/{new}/graph").status_code == 200
    assert viewer.post("/api/drafts/save", json=edit(new)).status_code == 403
    for client in (editor, viewer):
        assert client.delete(f"/api/repos/{repo}").status_code == 403
        assert client.delete(f"/api/repos/{new}").status_code == 403
        assert client.get(f"/api/repos/{repo}/sharing").status_code == 403
        assert client.post(f"/api/repos/{repo}/invitations", json={}).status_code == 403
        role = {"role": "owner"}
        address = f"/api/repos/{repo}/people/{person(client)}"
        assert client.put(address, json=role).status_code == 403
    address = f"/api/repos/{repo}/people/{person(owner)}"
    assert editor.delete(address).status_code == 403
    assert owner.delete(f"/api/repos/{new}").status_code == 204
    assert names(viewer) == ["shop"]
    assert owner.delete(f"/api/repos/{repo}").status_code == 204
    assert names(owner) == names(editor) == names(viewer) == []
    assert hosted.stored == {}


def test_invitations_expire_are_used_once_and_can_be_revoked(hosted, monkeypatch):
    owner, guest, late = visitor(hosted), visitor(hosted), visitor(hosted)
    repo = upload(owner)
    address = f"/api/repos/{repo}/invitations"
    made = owner.post(address, json={}).json()
    assert made["role"] == "viewer"
    # Only a digest is stored, so a copy of the database opens nothing.
    with records.records() as db:
        assert made["secret"] not in str(db.rows("select * from invitations"))
    assert made["secret"] not in owner.get(f"/api/repos/{repo}/sharing").text
    seen = stranger(hosted).post("/api/invitations/look", json=made).json()
    assert (seen["project"], seen["role"]) == ("shop", "viewer")
    out = stranger(hosted).post("/api/invitations/accept", json=made)
    assert out.status_code == 401
    # Whoever has access already does not use the link up.
    assert owner.post("/api/invitations/accept", json=made).status_code == 200
    assert guest.post("/api/invitations/accept", json=made).status_code == 200
    assert late.post("/api/invitations/accept", json=made).status_code == 410
    revoked = owner.post(address, json={"role": "editor"}).json()
    assert owner.delete(f"{address}/{revoked['id']}").status_code == 204
    assert late.post("/api/invitations/accept", json=revoked).status_code == 410
    old = owner.post(address, json={"days": 1}).json()
    now = time.time()
    monkeypatch.setattr(projects.time, "time", lambda: now + 86401)
    for path in ("look", "accept"):
        assert late.post("/api/invitations/" + path, json=old).status_code == 410
    assert owner.get(f"/api/repos/{repo}/sharing").json()["invitations"] == []
    for wrong in ({"role": "owner"}, {"days": 0}, {"days": 365}):
        assert owner.post(address, json=wrong).status_code == 422
    assert names(late) == []


def test_one_invitation_lets_only_one_person_in(hosted):
    owner = visitor(hosted)
    repo = upload(owner)
    made = owner.post(f"/api/repos/{repo}/invitations", json={}).json()
    guests = [visitor(hosted) for _ in range(6)]
    with ThreadPoolExecutor(6) as pool:
        replies = pool.map(
            lambda g: g.post("/api/invitations/accept", json=made).status_code, guests
        )
    assert sorted(replies) == [200] + [410] * 5
    assert len(owner.get(f"/api/repos/{repo}/sharing").json()["people"]) == 2


def test_access_that_is_taken_away_ends_at_once(hosted):
    owner, guest = visitor(hosted), visitor(hosted)
    repo = upload(owner)
    invited(owner, repo, guest, "editor")
    new = guest.post("/api/drafts/save", json=edit(repo)).json()["id"]
    paths = [f"/api/repos/{r}/graph" for r in (repo, new)]
    paths += [f"/api/source?repo={r}&path=a.py" for r in (repo, new)]
    assert all(guest.get(p).status_code == 200 for p in paths)
    address = f"/api/repos/{repo}/people/{person(guest)}"
    assert owner.put(address, json={"role": "viewer"}).status_code == 204
    assert guest.post("/api/drafts/save", json=edit(new)).status_code == 403
    assert guest.get(paths[0]).status_code == 200
    # The maps are still in the memory of this server, and must not be given out.
    assert owner.delete(address).status_code == 204
    assert all(guest.get(p).status_code == 404 for p in paths)
    assert guest.post("/api/drafts/analyze", json=edit(repo)).status_code == 404
    assert names(guest) == []


def test_a_project_always_has_an_owner(hosted):
    owner, second = visitor(hosted), visitor(hosted)
    repo = upload(owner)
    invited(owner, repo, second, "editor")
    me, them = (f"/api/repos/{repo}/people/{person(c)}" for c in (owner, second))
    assert owner.delete(me).status_code == 409
    assert owner.put(me, json={"role": "viewer"}).status_code == 409
    assert owner.put(them, json={"role": "owner"}).status_code == 204
    link = owner.post(f"/api/repos/{repo}/invitations", json={}).json()
    assert owner.delete(me).status_code == 204
    assert names(owner) == [] and second.delete(them).status_code == 409
    # What a former owner handed out ends with their access.
    reply = visitor(hosted).post("/api/invitations/accept", json=link)
    assert reply.status_code == 410


# Versions --------------------------------------------------------------------


def test_who_changed_what_when_and_from_which_version(hosted):
    owner, editor = visitor(hosted, "ann"), visitor(hosted, "bob")
    repo = upload(owner)
    invited(owner, repo, editor, "editor")
    second = owner.post("/api/drafts/save", json=edit(repo)).json()["id"]
    text = "from a import one\n\n\ndef two():\n    return one(2)\n"
    editor.post("/api/drafts/save", json=edit(second, "b.py", text))
    found = editor.get(f"/api/repos/{second}/versions").json()
    assert [(v["name"], v["by"], v["base"]) for v in found] == [
        ("shop", "ann", ""),
        ("shop-v2", "ann", "shop"),
        ("shop-v3", "bob", "shop-v2"),
    ]
    assert found[1]["files"] == [{"path": "a.py", "added": 1, "removed": 1}]
    assert found[2]["files"] == [{"path": "b.py", "added": 1, "removed": 1}]
    assert all(re.match(r"20\d\d-", v["saved"]) for v in found)


def test_edits_of_the_same_version_never_overwrite_each_other(hosted):
    ann, bob = visitor(hosted, "ann"), visitor(hosted, "bob")
    repo = upload(ann)
    invited(ann, repo, bob, "editor")
    first = ann.post("/api/drafts/save", json=edit(repo)).json()
    # Bob began from the same version and does not know about Ann's.
    theirs = edit(repo, text="def one(n):\n    return n + 2\n")
    before = dict(hosted.stored)
    refused = bob.post("/api/drafts/save", json=theirs)
    detail = refused.json()["detail"]
    assert refused.status_code == 409 and detail["newest"] == first["id"]
    assert detail["files"] == ["a.py"] and "ann saved shop-v2" in detail["message"]
    # Both changed a.py, so one cannot simply go on top of the other.
    merge = bob.post("/api/drafts/save", json={**theirs, "how": "merge"})
    assert merge.status_code == 409 and hosted.stored == before
    # Another file can, and then nobody's edit is lost.
    text = "from a import one\n\n\ndef two():\n    return one(2)\n"
    other = edit(repo, "b.py", text)
    assert bob.post("/api/drafts/save", json=other).json()["detail"]["files"] == []
    both = bob.post("/api/drafts/save", json={**other, "how": "merge"}).json()
    kept = [
        bob.get("/api/source", params={"repo": both["id"], "path": p}).json()["text"]
        for p in ("a.py", "b.py")
    ]
    assert "n + 1" in kept[0] and "one(2)" in kept[1]
    # Or it is kept beside the others, on purpose and named as what it is.
    apart = bob.post("/api/drafts/save", json={**theirs, "how": "apart"}).json()
    rows = ann.get(f"/api/repos/{repo}/versions").json()
    assert [(v["name"], v["base"]) for v in rows[1:]] == [
        ("shop-v2", "shop"),
        ("shop-v3", "shop-v2"),
        (apart["name"], "shop"),
    ]


def test_of_two_saves_at_the_same_time_one_is_told(hosted):
    ann, bob = visitor(hosted), visitor(hosted)
    repo = upload(ann)
    invited(ann, repo, bob, "editor")
    with ThreadPoolExecutor(2) as pool:
        codes = pool.map(
            lambda c: c.post("/api/drafts/save", json=edit(repo)).status_code,
            (ann, bob),
        )
        assert sorted(codes) == [200, 409]
    assert sorted(names(ann)) == ["shop", "shop-v2"]
    # The map of the one that was refused is not left behind.
    assert len(hosted.stored) == 2


# Projects from before accounts ------------------------------------------------


def earlier(hosted, tmp_path, key):
    """What a browser with this cookie had stored: an import and an edited version."""
    folder = projects.digest(key)
    root = tmp_path / "shop"
    root.mkdir(exist_ok=True)
    (root / "a.py").write_text("def one(): pass\n")
    token = store.workspace.set("guest")
    for repo, name in (("aaaaaaaa11111111", "shop"), ("bbbbbbbb22222222", "bank")):
        graph = index(root, persist=False).model_copy(update={"id": repo, "name": name})
        store.keep(f"{folder}/{repo}/{name}.gz", graph)
    version = "vaaaaaaaa11111111-6900000033333333"
    graph = graph.model_copy(update={"id": version, "name": "shop-v2", "patch": "+x"})
    store.keep(f"{folder}/{version}/shop-v2.gz", graph)
    store.workspace.reset(token)
    return version


def test_projects_from_before_accounts_are_claimed_once(hosted, tmp_path):
    key = "ab" * 32
    version = earlier(hosted, tmp_path, key)
    before = dict(hosted.stored)
    ann, bob = visitor(hosted), visitor(hosted)
    for client in (ann, bob):
        client.cookies.set("atlas", key)
    out = stranger(hosted)
    out.cookies.set("atlas", key)
    told = out.get("/api/session").json()
    # Names are for whoever can take the projects.
    assert (told["unclaimed"], told["unclaimed_names"]) == (3, [])
    told = ann.get("/api/session").json()
    assert told["unclaimed_names"] == ["bank", "shop", "shop-v2"]
    # The cookie alone opens nothing any more.
    assert names(out) == [] and out.post("/api/claim").status_code == 401
    assert out.get("/api/repos/aaaaaaaa11111111/graph").status_code == 404
    with ThreadPoolExecutor(2) as pool:
        got = [*pool.map(lambda c: c.post("/api/claim").json()["projects"], (ann, bob))]
    assert sorted(got) == [0, 3]
    winner, loser = (ann, bob) if got[0] else (bob, ann)
    assert sorted(names(winner)) == ["bank", "shop", "shop-v2"] and names(loser) == []
    assert loser.get("/api/repos/aaaaaaaa11111111/graph").status_code == 404
    assert winner.post("/api/claim").json()["projects"] == 0
    # Nothing was copied or lost, and versions stay with their project.
    assert hosted.stored == before
    rows = winner.get(f"/api/repos/{version}/versions").json()
    assert [(v["name"], v["version_of"]) for v in rows] == [
        ("shop", ""),
        ("shop-v2", "aaaaaaaa11111111"),
    ]
    assert rows[1]["saved"].startswith("2025-")
    assert winner.get(f"/api/repos/{version}/patch").text == "+x"
    # The old cookie is gone, and a copy of it leads to nothing.
    again = stranger(hosted)
    again.cookies.set("atlas", key)
    assert again.get("/api/session").json()["unclaimed"] == 0


def test_a_browser_without_projects_is_asked_about_only_once(hosted):
    client = stranger(hosted)
    client.cookies.set("atlas", "cd" * 32, domain="codeatlas.example")
    assert client.get("/api/session").json()["unclaimed"] == 0
    hosted.asked.clear()
    client.get("/api/session")
    assert hosted.asked == []


def test_ownership_outlives_a_deployment(hosted):
    owner, guest, other = visitor(hosted), visitor(hosted), visitor(hosted)
    repo = upload(owner)
    invited(owner, repo, guest)
    open_link = owner.post(f"/api/repos/{repo}/invitations", json={}).json()
    redeployed(hosted, owner, guest, other)
    assert names(owner) == names(guest) == ["shop"] and names(other) == []
    assert owner.post("/api/drafts/save", json=edit(repo)).status_code == 200
    assert guest.post("/api/drafts/save", json=edit(repo)).status_code == 403
    assert other.get(f"/api/repos/{repo}/graph").status_code == 404
    people = owner.get(f"/api/repos/{repo}/sharing").json()["people"]
    assert [p["role"] for p in people] == ["owner", "viewer"]
    accepted = other.post("/api/invitations/accept", json=open_link)
    assert accepted.status_code == 200

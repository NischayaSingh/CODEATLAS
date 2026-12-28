"""The hosted copy: the same backend, with accounts and stored projects around it.

Who asks is read from a signed cookie for every request and put in `workspace`. From
there on the storage looks up each project under that account, so no request reaches a
map without its role being checked. docs/HOSTING.md says how to set it up.
"""

import os
import secrets
import sys
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from starlette.datastructures import Headers, MutableHeaders
from starlette.middleware.sessions import SessionMiddleware
from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
os.environ["CODEATLAS_DATA"] = "/tmp/codeatlas"
# The only place where a server at Vercel may write.
os.environ.setdefault("COPILOT_CLI_EXTRACT_DIR", "/tmp/copilot-runtime")
# Prices of models are of no use here, and fetching them would delay the first answer.
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
from codeatlas.api import app as backend
from codeatlas.api import source
from codeatlas.assistant import github_copilot
from codeatlas.hosted import imports, own_copilot, sharing, signin
from codeatlas.hosted.projects import GUEST
from codeatlas.indexing.store import workspace
from codeatlas.workbench import OFFERED

app = FastAPI()


class Visitor:
    """Says who asks, and refuses what no page of this site would send."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "websocket":
            # Live rooms and file watching belong to a computer of one's own.
            return await send({"type": "websocket.close", "code": 1008})
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        origin = headers.get("origin")
        if (
            origin
            and scope["method"] not in ("GET", "HEAD", "OPTIONS")
            and urlsplit(origin).netloc != headers.get("host")
        ):
            refusal = JSONResponse({"detail": "Sent from another site"}, 403)
            return await refusal(scope, receive, send)
        asking = HTTPConnection(scope)
        person = signin.who(asking)
        workspace.set(person)
        github_copilot.visitor.set(
            "" if person == GUEST else own_copilot.token(asking.session)
        )

        async def private(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = "private, no-store"
                # Vercel limits an answer sent in one go to 4.5 MB, but not one that
                # arrives in parts, which is what an answer without a length is.
                if headers.get("content-encoding") and "content-length" in headers:
                    del headers["content-length"]
            elif message.get("body") and not message.get("more_body"):
                await send({**message, "more_body": True})
                message = {"type": "http.response.body", "body": b""}
            await send(message)

        await self.app(scope, receive, private)


# The last one added sees a request first: the cookie is read, then the visitor known.
# A map is mostly repeated words. Compressed, and sent as it is compressed, it is
# not held to the 4.5 MB that Vercel allows for an answer sent in one go.
app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=6)
app.add_middleware(Visitor)
app.add_middleware(
    SessionMiddleware,
    # Without a secret nobody can sign in, and there is nothing to protect.
    secret_key=signin.secret() or secrets.token_hex(32),
    session_cookie="codeatlas",
    max_age=30 * 86400,
    same_site="lax",
    https_only=True,
)

app.include_router(signin.router)
app.include_router(sharing.router)
app.include_router(imports.router)
# The backend refuses source reads unless it runs on the reader's own computer. Here
# each request is checked against the reader's role, so they may read. Files of a
# stored project are never written; edits are kept as a version of their own.
app.get("/api/source")(source)
for address, answer, method in OFFERED:
    app.add_api_route("/api" + address, answer, methods=[method])
app.mount("/api", backend)

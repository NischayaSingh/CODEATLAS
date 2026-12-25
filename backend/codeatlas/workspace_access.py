"""Gate filesystem features that require a trusted local deployment."""

import os
from urllib.parse import urlsplit

from fastapi import HTTPException, WebSocketException
from fastapi.requests import HTTPConnection
from fastapi.routing import APIRoute

# "testserver" is the name the test client uses. It is not a public host name.
LOCAL = {"localhost", "127.0.0.1", "::1", "testserver"}


def workspace_enabled() -> bool:
    return os.getenv("CODEATLAS_ENABLE_WORKSPACE") == "1"


def same_computer(headers) -> bool:
    """Refuse other websites, which a browser would otherwise let in.

    The Host check stops a site that points its own name at this computer. The
    Origin check stops cross-site uploads and WebSockets.
    """
    extra = os.getenv("CODEATLAS_ALLOWED_HOSTS", "").lower().split(",")
    allowed = LOCAL | {h.strip() for h in extra if h.strip()}
    try:
        host = urlsplit("//" + headers.get("host", "")).hostname
        origin = headers.get("origin")
        return host in allowed and (
            origin is None or urlsplit(origin).hostname in allowed
        )
    except ValueError:
        return False


class WorkspaceRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def guarded(request):
            if not workspace_enabled():
                raise HTTPException(403, "Workspace access is disabled")
            if not same_computer(request.headers):
                raise HTTPException(403, "Workspace access is limited to this computer")
            return await handle(request)

        return guarded


def require_workspace_socket(connection: HTTPConnection) -> None:
    if not workspace_enabled():
        raise WebSocketException(code=1008, reason="Workspace access is disabled")
    if not same_computer(connection.headers):
        raise WebSocketException(
            code=1008, reason="Workspace access is limited to this computer"
        )

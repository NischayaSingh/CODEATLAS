"""Gate filesystem features that require a trusted local deployment."""

import os

from fastapi import HTTPException, WebSocketException
from fastapi.routing import APIRoute


def workspace_enabled() -> bool:
    return os.getenv("CODEATLAS_ENABLE_WORKSPACE") == "1"


class WorkspaceRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def guarded(request):
            if not workspace_enabled():
                raise HTTPException(403, "Workspace access is disabled")
            return await handle(request)

        return guarded


def require_workspace_socket() -> None:
    if not workspace_enabled():
        raise WebSocketException(code=1008, reason="Workspace access is disabled")

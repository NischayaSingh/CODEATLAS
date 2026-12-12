import asyncio
from uuid import uuid4

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field, ValidationError

router = APIRouter()
rooms = {}


class Presence(BaseModel):
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    scale: float = Field(default=1, ge=0.5, le=4)
    panX: float = Field(ge=-10, le=10)
    panY: float = Field(ge=-10, le=10)
    level: int = Field(ge=0, le=3)
    selected: str = Field(max_length=2000)
    presenting: bool


@router.websocket("/ws/room/{repo}")
async def room(ws: WebSocket, repo: str):
    await ws.accept()
    uid = uuid4().hex[:8]
    peers = rooms.setdefault(repo, {})
    peers[uid] = ws

    async def publish(data):
        await asyncio.gather(
            *(
                p.send_json({"user": uid, "state": data})
                for k, p in list(peers.items())
                if k != uid
            ),
            return_exceptions=True,
        )

    try:
        while True:
            state = Presence.model_validate(await ws.receive_json())
            await publish(state.model_dump())
    except (WebSocketDisconnect, ValidationError, ValueError):
        pass
    finally:
        peers.pop(uid, None)
        await publish(None)
        if not peers:
            rooms.pop(repo, None)

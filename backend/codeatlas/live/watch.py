"""Watch an opted-in workspace and publish graph deltas to its open views."""

import asyncio
import logging
import sys
from pathlib import Path

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from watchfiles import awatch

from ..indexing.engine import ADAPTERS, SKIP, index
from ..indexing.store import load, root_for
from ..workspace_access import require_workspace_socket

router = APIRouter()


@router.websocket("/ws/repos/{repo}", dependencies=[Depends(require_workspace_socket)])
async def watch(ws: WebSocket, repo: str):
    await ws.accept()
    try:
        root = root_for(repo)
        current = load(repo)
    except KeyError:
        await ws.close(code=1008)
        return

    def relevant(_, path):
        p = Path(path)
        return p.suffix.lower() in ADAPTERS and not SKIP.intersection(
            p.relative_to(root).parts
        )

    async def send_changes():
        nonlocal current
        async for _ in awatch(
            root,
            watch_filter=relevant,
            debounce=300,
            force_polling=True if sys.platform == "darwin" else None,
            poll_delay_ms=500,
        ):
            try:
                updated = await asyncio.to_thread(index, root)
            except Exception:  # keep watching: the next save may well succeed
                logging.exception("Could not re-index %s", root)
                continue
            old = {e.id for e in current.edges}
            new = {e.id for e in updated.edges}
            await ws.send_json(
                {
                    "added": sorted(new - old),
                    "removed": sorted(old - new),
                    "files": [
                        p
                        for p in set(updated.sources) | set(current.sources)
                        if current.sources.get(p) != updated.sources.get(p)
                    ],
                }
            )
            current = updated

    task = asyncio.create_task(send_changes())
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

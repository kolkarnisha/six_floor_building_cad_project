"""WebSocket progress channel:  ws://host/progress?client_id=<id>

Long-running jobs run in a worker thread and call the sync callback produced by
``ProgressManager.callback``; messages are marshalled back to the event loop and
broadcast to every socket registered under that client id.
"""
from __future__ import annotations

import asyncio
import time
from collections import defaultdict
from typing import Callable, Dict, Optional, Set

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from loguru import logger

router = APIRouter()


class ProgressManager:
    def __init__(self) -> None:
        self.sockets: Dict[str, Set[WebSocket]] = defaultdict(set)
        self.last: Dict[str, dict] = {}

    async def connect(self, ws: WebSocket, client_id: str) -> None:
        await ws.accept()
        self.sockets[client_id].add(ws)
        if client_id in self.last:
            await ws.send_json(self.last[client_id])

    def disconnect(self, ws: WebSocket, client_id: str) -> None:
        self.sockets[client_id].discard(ws)
        if not self.sockets[client_id]:
            self.sockets.pop(client_id, None)

    async def send(self, client_id: str, payload: dict) -> None:
        self.last[client_id] = payload
        for ws in list(self.sockets.get(client_id, ())):
            try:
                await ws.send_json(payload)
            except Exception:
                self.disconnect(ws, client_id)

    def callback(self, client_id: Optional[str], loop: asyncio.AbstractEventLoop, job: str,
                 span: tuple = (0, 100)) -> Callable[[int, str], None]:
        """Sync callback ``fn(percent, message)``; ``span`` maps a stage's 0-100 into the overall range."""
        lo, hi = span

        def fn(pct: int, message: str) -> None:
            if not client_id:
                return
            overall = int(lo + (hi - lo) * max(0, min(100, pct)) / 100)
            payload = {"type": "progress", "job": job, "percent": overall, "message": message, "ts": time.time()}
            asyncio.run_coroutine_threadsafe(self.send(client_id, payload), loop)

        return fn

    def finish(self, client_id: Optional[str], loop: asyncio.AbstractEventLoop, job: str, message: str,
               ok: bool = True) -> None:
        if not client_id:
            return
        payload = {"type": "done" if ok else "error", "job": job, "percent": 100 if ok else 0,
                   "message": message, "ts": time.time()}
        asyncio.run_coroutine_threadsafe(self.send(client_id, payload), loop)


manager = ProgressManager()


@router.websocket("/progress")
async def progress_socket(websocket: WebSocket, client_id: str = Query("default", max_length=64)):
    await manager.connect(websocket, client_id)
    try:
        while True:
            msg = await websocket.receive_text()        # keep-alive pings from the browser
            if msg == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        manager.disconnect(websocket, client_id)
    except Exception as exc:  # pragma: no cover
        logger.debug("progress socket closed: {}", exc)
        manager.disconnect(websocket, client_id)

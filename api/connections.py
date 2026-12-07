"""Manage WebSocket connections and distribute live market snapshots."""

import asyncio
import logging

from fastapi import WebSocket

logger = logging.getLogger(__name__)

MarketSnapshot = tuple[str, ...]
ClientQueue = asyncio.Queue[MarketSnapshot]

class ConnectionManager:
    def __init__(self) -> None:
        self._clients: dict[WebSocket, ClientQueue] = {}
        self._has_clients = asyncio.Event()

    async def connect(self, websocket: WebSocket) -> ClientQueue:
        await websocket.accept()
        queue: ClientQueue = asyncio.Queue(maxsize=1)
        self._clients[websocket] = queue
        self._has_clients.set()

        logger.info("WebSockety connected: %s | Active clients: %d", websocket.client, len(self._clients))
        return queue

    def disconnect(self, websocket: WebSocket) -> None:
        self._clients.pop(websocket, None)
        if not self._clients:
            self._has_clients.clear()

        logger.info("WebSocket disconnected: %s | Active clients: %d", websocket.client, len(self._clients),)

    async def wait_for_clients(self) -> None:
        await self._has_clients.wait()

    def broadcast(self, snapshot: MarketSnapshot) -> None:
        for queue in self._clients.values():
            if queue.full():
                queue.get_nowait()

            queue.put_nowait(snapshot)
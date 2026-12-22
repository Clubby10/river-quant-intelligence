import asyncio
import json
from datetime import UTC, datetime, timedelta
from threading import Event
from unittest.mock import AsyncMock

import pytest

from api import main, streaming


def test_websocket_degraded_snapshot_and_disconnect(client, monkeypatch):
    # TestClient cancels the ASGI task on context exit. Let the handler finish
    # its own disconnect cleanup before the client tears down the session.
    disconnected = Event()

    async def stream(websocket, manager):
        await streaming.stream_market_data(websocket, manager)
        disconnected.set()

    monkeypatch.setattr(main, "stream_market_data", stream)
    with client.websocket_connect("/ws/market") as ws:
        snapshot = [ws.receive_json() for _ in range(4)]
        assert [message["source"] for message in snapshot[:3]] == [
            "market_price",
            "market_stats",
            "prediction",
        ]
        assert snapshot[-1]["type"] == "health"
        assert snapshot[-1]["data"]["backend_api"] == "healthy"
        ws.close()
        assert disconnected.wait(timeout=2)


@pytest.mark.asyncio
async def test_expired_and_duplicate_forecasts_are_suppressed():
    now = datetime.now(UTC)

    def forecast(seconds):
        end = now + timedelta(seconds=seconds)
        return json.dumps(
            {"type": "prediction", "data": {"horizon_end": end.isoformat()}}
        )

    current = forecast(60)
    queue = asyncio.Queue()
    for value in [forecast(-60), current, current]:
        queue.put_nowait(("price", "stats", value, "health"))
    socket = AsyncMock()
    task = asyncio.create_task(streaming.send_market_snapshots(socket, queue))
    try:
        async with asyncio.timeout(2):
            while not queue.empty():
                await asyncio.sleep(0)
        sent = [c.args[0] for c in socket.send_text.await_args_list]
        assert sent == [
            "price",
            "stats",
            "health",
            "price",
            "stats",
            current,
            "price",
            "stats",
        ]
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

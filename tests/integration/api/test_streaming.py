import asyncio
from datetime import datetime, timedelta, timezone
import json
from unittest.mock import AsyncMock

import pytest

pytestmark = pytest.mark.pykx
pytest.importorskip("pykx")

from api import streaming


def test_websocket_degraded_snapshot_and_disconnect(client):
    with client.websocket_connect("/ws/market") as ws:
        snapshot = [ws.receive_json() for _ in range(4)]
        assert [message["source"] for message in snapshot[:3]] == [
            "market_price",
            "market_stats",
            "prediction",
        ]
        assert snapshot[-1]["type"] == "health"
        assert snapshot[-1]["data"]["backend_api"] == "healthy"


@pytest.mark.asyncio
async def test_expired_and_duplicate_forecasts_are_suppressed():
    now = datetime.now(timezone.utc)

    def forecast(seconds):
        end = now + timedelta(seconds=seconds)
        return json.dumps(
            dict(type="prediction", data={"horizon_end": end.isoformat()})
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

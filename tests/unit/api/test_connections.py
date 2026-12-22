import asyncio
from unittest.mock import AsyncMock

import pytest

from api.connections import ConnectionManager


@pytest.mark.asyncio
async def test_slow_clients_only_receive_latest_and_last_disconnect_pauses_producer():
    manager = ConnectionManager()
    waiting = asyncio.create_task(manager.wait_for_clients())
    await asyncio.sleep(0)
    assert not waiting.done()
    fast, slow = AsyncMock(), AsyncMock()
    first = await manager.connect(fast)
    second = await manager.connect(slow)
    await asyncio.wait_for(waiting, 1)
    manager.broadcast(("old",))
    assert first.get_nowait() == ("old",)
    manager.broadcast(("latest",))
    assert first.get_nowait() == second.get_nowait() == ("latest",)
    assert second.empty()
    manager.disconnect(slow)
    manager.broadcast(("last",))
    assert first.get_nowait() == ("last",)
    assert second.empty()
    manager.disconnect(fast)
    pending = asyncio.create_task(manager.wait_for_clients())
    await asyncio.sleep(0)
    assert not pending.done()
    pending.cancel()
    with pytest.raises(asyncio.CancelledError):
        await pending

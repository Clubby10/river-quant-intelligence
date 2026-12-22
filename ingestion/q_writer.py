"""Submit normalized trades to the tickerplant through async IPC."""

from contextlib import asynccontextmanager
from typing import AsyncIterator

import pykx as kx

from config import settings

from .trade_types import to_q_row

Q_HOST = settings.network.host
Q_PORT = settings.network.tp_port

ACCEPT_TRADE = ".tp.acceptTrade"

def check_acknowledgement(result) -> None:
    if result.py() is not True:
        raise RuntimeError("Tickerplant did not acknowledge the event.")

class QWriter:
    def __init__(self, connection: kx.AsyncQConnection) -> None:
        self._connection = connection

    async def write_trade(self, record: dict) -> bool:
        result = await self._connection(ACCEPT_TRADE, to_q_row(record))
        check_acknowledgement(result)
        return True

    async def journal_count(self) -> int:
        result = await self._connection(".tp.logCount")
        return result.py()


@asynccontextmanager
async def open_writer(host: str = Q_HOST, port: int = Q_PORT,) -> AsyncIterator[QWriter]:
    async with kx.AsyncQConnection(host=host, port=port) as connection:
        yield QWriter(connection)

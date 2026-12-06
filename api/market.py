"""Retrieve market prices and analytics from kdb+/q."""

import logging
from datetime import timezone

import pykx as kx
from fastapi import HTTPException
from pydantic import AwareDatetime, BaseModel, Field

logger = logging.getLogger(__name__)

RDB_HOST = "127.0.0.1"
RDB_PORT = 5001

class MarketPriceResponse(BaseModel):
    symbol: str
    price: float = Field(gt=0)
    timestamp: AwareDatetime

LATEST_PRICE_QUERY = """
{[s]
    rows:select eventTime,price,tradeId
        from trades
        where sym=s;

    if[0=count rows;
        :rows];

    latestTime:max rows`eventTime;

    candidates:select from rows
        where eventTime=latestTime;

    1#`tradeId xdesc candidates
}
"""

async def get_market_price(symbol: str) -> MarketPriceResponse:
    try:
        async with kx.AsyncQConnection(host=RDB_HOST, port=RDB_PORT, connection_timeout=1.0, timeout=1.0,) as connection:
            result = await connection(LATEST_PRICE_QUERY, kx.SymbolAtom(symbol),)
            rows = result.py()
    except (kx.PyKXException, OSError, RuntimeError) as error:
        logger.exception("Could not retrieve market price")
        raise HTTPException(status_code=503, detail="Market database is unavailable") from error

    if not rows["price"]:
        raise HTTPException(status_code=503, detail=f"No trade data available for {symbol}")

    event_time = rows["eventTime"][0]
    price = rows["price"][0]

    return MarketPriceResponse(symbol=symbol, price=price, timestamp=event_time.replace(tzinfo=timezone.utc))
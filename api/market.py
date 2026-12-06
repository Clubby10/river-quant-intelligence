"""Retrieve market prices and analytics from kdb+/q."""

import logging
from datetime import timezone

import pykx as kx
from fastapi import HTTPException
from pydantic import AwareDatetime, BaseModel, Field
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)

RDB_HOST = "127.0.0.1"
RDB_PORT = 5001

HDB_HOST = "127.0.0.1"
HDB_PORT = 5012

PRICE_CHANGE_WINDOW = timedelta(minutes=10)
REFERENCE_MAX_AGE = timedelta(seconds=60)

class MarketPriceResponse(BaseModel):
    symbol: str
    price: float = Field(gt=0)
    change_24h_pct: float | None = None
    timestamp: AwareDatetime

def calculate_percentage_change(current_price: float, previous_price: float,) -> float:
    if previous_price <= 0:
        raise ValueError("Previous price must be positive")
    return ((current_price - previous_price) / previous_price) * 100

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

RDB_REFERENCE_QUERY = """
{[s;startTime;cutoff]
    rows:select eventTime,price,tradeId
        from trades
        where sym=s,
            eventTime>=startTime,
            eventTime<=cutoff;

    if[0=count rows;
        :rows];

    1#`eventTime`tradeId xdesc rows
}
"""

HDB_REFERENCE_QUERY = """
{[s;startTime;cutoff]
    empty:0#.late.empty;

    if[not `sym in key .hdb.root;
        :empty];

    days:distinct `date$(startTime;cutoff);
    days:days where days in .Q.PV;

    if[0=count days;
        :empty];

    history:raze .hdb.tradesForDay each days;

    rows:select eventTime,price,tradeId
        from history
        where sym=s,
            eventTime>=startTime,
            eventTime<=cutoff;

    if[0=count rows;
        :rows];

    1#`eventTime`tradeId xdesc rows
}
"""

async def read_refrence_trade(host: str, port: int, query: str, symbol: str, cutoff: datetime) -> tuple[datetime, int, float] | None:
    start_time = cutoff - REFERENCE_MAX_AGE

    async with kx.AsyncQConnection(host=host, port=port, connection_timeout=1.0, timeout=5.0) as connection:
        result = await connection(query, kx.SymbolAtom(symbol), kx.TimestampAtom(start_time.replace(tzinfo=None)), 
                                  kx.TimestampAtom(cutoff.replace(tzinfo=None)),)

        rows = result.py()

    if not rows["price"]:
        return None

    return (rows["eventTime"][0],
            rows["tradeId"][0],
            rows["price"][0])

async def get_reference_price(symbol: str, event_time: datetime) -> float | None:
    cutoff = event_time - PRICE_CHANGE_WINDOW

    sources = ((RDB_HOST, RDB_PORT, RDB_REFERENCE_QUERY), (HDB_HOST, HDB_PORT, HDB_REFERENCE_QUERY),)

    candidates = []

    for host, port, query in sources:
        try:
            trade = await read_refrence_trade(host, port, query, symbol, cutoff,)
        except (kx.PyKXException, OSError, RuntimeError):
            logger.warning("Reference price lookup failed on port %s", port, exc_info=True,)
            continue

        if trade is not None:
            candidates.append(trade)

    if not candidates:
        return None

    latest_trade = max(candidates, key=lambda trade: (trade[0], trade[1]),)

    return latest_trade[2]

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

    event_time = rows["eventTime"][0].replace(tzinfo=timezone.utc)
    price = rows["price"][0]
    reference_price = await get_reference_price(symbol, event_time,)
    change_24_pct = None 

    if reference_price is not None and reference_price > 0:
        change_24_pct = calculate_percentage_change(price, reference_price)

    return MarketPriceResponse(symbol=symbol, price=price, change_24h_pct=change_24_pct, timestamp=event_time,)
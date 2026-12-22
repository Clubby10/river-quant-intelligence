"""Retrieve market prices and analytics from kdb+/q."""

import logging

import pykx as kx
from fastapi import HTTPException
from pydantic import AwareDatetime, BaseModel, Field
from datetime import datetime, timedelta, timezone
from math import isfinite

from config import settings

logger = logging.getLogger(__name__)

RDB_HOST = settings.network.host
RDB_PORT = settings.network.rdb_port

HDB_HOST = settings.network.host
HDB_PORT = settings.network.hdb_port

PRICE_CHANGE_WINDOW = timedelta(minutes=10)
REFERENCE_MAX_AGE = timedelta(seconds=60)

STATS_WINDOW = timedelta(seconds=60)
MAX_QUOTE_AGE = timedelta(seconds=5)

class MarketPriceResponse(BaseModel):
    symbol: str
    price: float = Field(gt=0)
    change_10m_pct: float | None = None
    timestamp: AwareDatetime

class MarketStatsResponse(BaseModel):
    symbol: str 
    spread_bps: float = Field(ge=0)
    momentum_60s_bps: float | None
    volatility_60s_bps: float | None = Field(ge=0)
    timestamp: AwareDatetime

class MarketHistoryPoint(BaseModel):
    timestamp: AwareDatetime
    price: float = Field(gt=0)

class MarketHistoryResponse(BaseModel):
    symbol: str
    seconds: int
    points: list[MarketHistoryPoint]

def calculate_percentage_change(current_price: float, previous_price: float,) -> float:
    if previous_price <= 0:
        raise ValueError("Previous price must be positive")
    return ((current_price - previous_price) / previous_price) * 100

# --- Database queries ---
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

RECENT_QUOTES_QUERY = """
{[s;startTime;endTime]
    rows:select from quotes
        where sym=s,
            receiveTime>=startTime,
            receiveTime<endTime;

    `receiveTime xasc rows
}
"""

MARKET_STATS_QUERY = """
{[rows;s;target;maxAge]
    startTime:target-0D00:01:00;
    endTime:target+0D00:00:01;

    grid:.features.secondGrid[s;startTime;endTime];

    metrics:.features.quoteMetrics[rows];

    sampled:.features.sampleQuotes[
        grid;
        metrics;
        maxAge
        ];

    enriched:.features.rollingQuoteFeatures[sampled];

    -1#select
        predictionTime,
        quoteFresh,
        priceHistoryReady,
        spreadBps,
        momentum60sBps,
        volatility60sBps
        from enriched
}
"""

RDB_HISTORY_QUERY = """
{[s;startTime;endTime]
    select eventTime,price,tradeId
        from trades
        where sym=s,
            eventTime>=startTime,
            eventTime<endTime
}
"""

HDB_HISTORY_QUERY = """
{[s;startTime;endTime]
    empty:select eventTime,price,tradeId
        from .late.empty;

    if[not `sym in key .hdb.root;
        :empty];

    day:`date$startTime;

    if[not day in .Q.PV;
        :empty];

    history:.hdb.tradesForDay[day];

    select eventTime,price,tradeId
        from history
        where sym=s,
            eventTime>=startTime,
            eventTime<endTime
}
"""

HISTORY_AGGREGATION_QUERY = """
{[rows]
    ordered:`eventTime`tradeId xasc rows;

    history:0!select
        price:last price
        by timestamp:0D00:00:01 xbar eventTime
        from ordered;

    `timestamp xasc history
}
"""

async def read_history_trades(host: str, port: int, query: str, symbol: str, start_time: datetime, end_time: datetime,) -> kx.Table:
    async with kx.AsyncQConnection(
        host=host,
        port=port,
        connection_timeout=1.0,
        timeout=5.0,
    ) as connection:
        return await connection(
            query,
            kx.SymbolAtom(symbol),
            kx.TimestampAtom(start_time.replace(tzinfo=None)),
            kx.TimestampAtom(end_time.replace(tzinfo=None)),
        )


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
    change_10m_pct = None 

    if reference_price is not None and reference_price > 0:
        change_10m_pct = calculate_percentage_change(price, reference_price)

    return MarketPriceResponse(symbol=symbol, price=price, change_10m_pct=change_10m_pct, timestamp=event_time,)

async def get_market_stats(symbol: str) -> MarketStatsResponse:
    target = (datetime.now(timezone.utc).replace(microsecond=0) - timedelta(seconds=1))

    start_time = target - STATS_WINDOW - MAX_QUOTE_AGE
    end_time = target + timedelta(seconds=1)

    try:
        async with kx.AsyncQConnection(host=RDB_HOST, port=RDB_PORT, connection_timeout=1.0, timeout=2.0) as connection:
            quotes = await connection(RECENT_QUOTES_QUERY,
                                      kx.SymbolAtom(symbol),
                                      kx.TimestampAtom(start_time.replace(tzinfo=None)),
                                      kx.TimestampAtom(end_time.replace(tzinfo=None)),)

            result = kx.q(MARKET_STATS_QUERY,
                           quotes,
                           kx.SymbolAtom(symbol),
                           kx.TimestampAtom(target.replace(tzinfo=None)),
                           kx.TimespanAtom(MAX_QUOTE_AGE))

            rows = result.py()
    except (kx.PyKXException, OSError, RuntimeError) as error:
        logger.exception("Could not calculate market statistics")
        raise HTTPException(status_code=503, detail="Market statistics are unavailable",) from error

    if not rows["quoteFresh"][0]:
        raise HTTPException(status_code=503, detail=f"No fresh quote available for {symbol}",)

    spread = rows["spreadBps"][0]

    if not isfinite(spread):
        raise HTTPException(status_code=503, detail="Current spread is unavailable")

    momentum = None
    volatility = None

    if rows["priceHistoryReady"][0]:
        momentum = rows["momentum60sBps"][0]
        volatility = rows["volatility60sBps"][0]

        if not isfinite(momentum):
            momentum = None
        if not isfinite(volatility):
            volatility = None

    return MarketStatsResponse(symbol=symbol,
                               spread_bps=spread,
                               momentum_60s_bps=momentum,
                               volatility_60s_bps=volatility,
                               timestamp=target,)

async def get_market_history(symbol: str, seconds: int,) -> MarketHistoryResponse:
    end_time = datetime.now(timezone.utc).replace(microsecond=0)
    start_time = end_time - timedelta(seconds=seconds)

    try:
        trades = await read_history_trades(
            RDB_HOST,
            RDB_PORT,
            RDB_HISTORY_QUERY,
            symbol,
            start_time,
            end_time,
        )

        if start_time.date() < end_time.date():
            historical_trades = await read_history_trades(
                HDB_HOST,
                HDB_PORT,
                HDB_HISTORY_QUERY,
                symbol,
                start_time,
                end_time,
            )

            trades = kx.q(
                "{[recent;historical] recent,historical}",
                trades,
                historical_trades,
            )

        result = kx.q(HISTORY_AGGREGATION_QUERY, trades,)
        rows = result.py()

    except (kx.PyKXException, OSError, RuntimeError) as error:
        logger.exception("Could not retrieve market history")
        raise HTTPException(status_code=503, detail="Market history is unavailable",) from error

    points = [
        MarketHistoryPoint(
            timestamp=timestamp.replace(tzinfo=timezone.utc),
            price=price,
        )
        for timestamp, price in zip(
            rows["timestamp"],
            rows["price"],
            strict=True,
        )
    ]

    return MarketHistoryResponse(
        symbol=symbol,
        seconds=seconds,
        points=points,
    )
"""Check database availability, market feed freshness, and prediction freshness."""

import logging
import sqlite3
import asyncio

from contextlib import closing
from datetime import datetime, timedelta, timezone
from typing import Literal
from pydantic import BaseModel

import pykx as kx

from config import settings

ComponentStatus = Literal["healthy", "unhealthy", "unknown"]

class HealthResponse(BaseModel):
    market_feed: ComponentStatus
    database: ComponentStatus
    prediction_engine: ComponentStatus
    backend_api: ComponentStatus

logger = logging.getLogger(__name__)

SYMBOL = settings.exchange.symbol
PREDICTION_MAX_AGE = timedelta(seconds=settings.api.prediction_max_age_seconds)
PREDICTION_LOG = settings.paths.prediction_log

FEED_QUERY = """
{[s;maxAge]
    latestTrade:exec max receiveTime from trades where sym=s;
    latestQuote:exec max receiveTime from quotes where sym=s;
    times:(latestTrade;latestQuote);
    now:.z.p;
    all times within (now-maxAge;now)
}
"""

async def check_market_data() -> tuple[ComponentStatus, ComponentStatus]:
    try: 
        async with kx.AsyncQConnection(
                host=settings.network.host,
                port=settings.network.rdb_port,
                connection_timeout=1.0,
                timeout=1.0,) as connection:
            result = await connection(
                FEED_QUERY,
                kx.SymbolAtom(SYMBOL),
                kx.TimespanAtom(timedelta(seconds=settings.api.feed_max_age_seconds)),
            )
            feed_is_fresh = result.py()
    except (kx.PyKXException, OSError, RuntimeError):
        logger.warning("Could not query the market RDB", exc_info=True)
        return "unhealthy", "unknown"

    return "healthy", "healthy" if feed_is_fresh else "unhealthy"

def check_prediction_engine() -> ComponentStatus:
    if not PREDICTION_LOG.is_file():
        return "unknown"

    try:
        uri = f"{PREDICTION_LOG.as_uri()}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=1.0)) as connection:
            row = connection.execute(
                """
                SELECT prediction_time
                FROM predictions
                WHERE sym = ?
                ORDER BY prediction_time DESC
                LIMIT 1
                """,
                (SYMBOL,),
            ).fetchone()

        if row is None:
            return "unknown"

        target = datetime.fromisoformat(row[0].replace("Z", "+00:00"))
        if target.tzinfo is None:
            raise ValueError("Prediction timestamp is missing its UTC offset")

        age = datetime.now(timezone.utc) - target
    except (sqlite3.Error, ValueError, TypeError):
        logger.warning("Could not read prediction health", exc_info=True)
        return "unknown"

    return "healthy" if timedelta(0) <= age <= PREDICTION_MAX_AGE else "unhealthy"

async def get_system_health() -> HealthResponse:
    database, market_feed = await check_market_data()
    prediction_engine = await asyncio.to_thread(check_prediction_engine)

    return HealthResponse(market_feed=market_feed, database=database,
                          prediction_engine=prediction_engine, backend_api="healthy",)

"""Stream live market updates to connected WebSocket clients"""

import asyncio
import logging 
import json
from datetime import datetime, timezone
from typing import Literal

from fastapi import HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from config import settings

from .connections import ConnectionManager, MarketSnapshot
from .health import HealthResponse, get_system_health
from .market import MarketPriceResponse, MarketStatsResponse, get_market_price, get_market_stats
from .prediction import PredictionResponse, get_current_prediction

logger = logging.getLogger(__name__)

MARKET_UPDATE_INTERVAL = settings.api.market_interval_seconds
HEALTH_UPDATE_INTERVAL = settings.api.health_interval_seconds

class MarketPriceMessage(BaseModel):
    type: Literal["market_price"] = "market_price"
    data: MarketPriceResponse

class MarketStatsMessage(BaseModel):
    type: Literal["market_stats"] = "market_stats"
    data: MarketStatsResponse

class PredictionMessage(BaseModel):
    type: Literal["prediction"] = "prediction"
    data: PredictionResponse

class HealthMessage(BaseModel):
    type: Literal["health"] = "health"
    data: HealthResponse

class StreamErrorMessage(BaseModel):
    type: Literal["error"] = "error"
    source: Literal["market_price", "market_stats", "prediction", "health",]
    detail: str

async def build_price_message(symbol: str) -> str:
    try:
        price = await get_market_price(symbol)
        message = MarketPriceMessage(data=price)
    except HTTPException as error:
        message = StreamErrorMessage(source="market_price",detail=str(error.detail),)

    return message.model_dump_json()

async def build_stats_message(symbol: str) -> str:
    try:
        stats = await get_market_stats(symbol)
        message = MarketStatsMessage(data=stats)
    except HTTPException as error:
        message = StreamErrorMessage(source="market_stats", detail=str(error.detail),)

    return message.model_dump_json()

async def build_prediction_message() -> str:
    try:
        prediction = await asyncio.to_thread(get_current_prediction)
        message = PredictionMessage(data=prediction)
    except HTTPException as error:
        message = StreamErrorMessage(source="prediction",detail=str(error.detail),)
    
    return message.model_dump_json()

async def build_health_message() -> str:
    health = await get_system_health()
    message = HealthMessage(data=health)
    return message.model_dump_json()

async def market_data_producer(manager: ConnectionManager, symbol: str) -> None:
    loop = asyncio.get_running_loop()
    health_message: str | None = None
    next_health_update = loop.time()
    logger.info("Market data producer started")

    try:
        while True:
            await manager.wait_for_clients()
            started = loop.time()
            try:
                price_message = await build_price_message(symbol)
                stats_message = await build_stats_message(symbol)
                prediction_message = await build_prediction_message()

                if health_message is None or loop.time() >= next_health_update:
                    health_message = await build_health_message()
                    next_health_update = (loop.time() + HEALTH_UPDATE_INTERVAL)

                snapshot: MarketSnapshot = (price_message,
                                            stats_message,
                                            prediction_message,
                                            health_message,)
                manager.broadcast(snapshot)
            except Exception:
                logger.exception("Market data update failed")

            elapsed = loop.time() - started
            delay = max(0.0, MARKET_UPDATE_INTERVAL - elapsed)
            await asyncio.sleep(delay)
    except asyncio.CancelledError:
        logger.info("Market data producer stopped")
        raise

async def send_market_snapshots(websocket: WebSocket, queue: asyncio.Queue[MarketSnapshot]) -> None:
    loop = asyncio.get_running_loop()
    last_prediction: str | None = None
    next_health_send = loop.time()


    while True:
        snapshot = await queue.get()
        price, stats, predcition, health = snapshot

        await websocket.send_text(price)
        await websocket.send_text(stats)

        if predcition != last_prediction:
            payload = json.loads(predcition)
            expired = False
            if payload["type"] == "prediction":
                horizon_end = datetime.fromisoformat(payload["data"]["horizon_end"])
                expired = datetime.now(timezone.utc) >= horizon_end

            if not expired:
                await websocket.send_text(predcition)
                last_prediction = predcition

        if loop.time() >= next_health_send:
            await websocket.send_text(health)
            next_health_send = (loop.time() + HEALTH_UPDATE_INTERVAL)

async def wait_for_disconnect(websocket: WebSocket) -> None:
    while True:
        message = await websocket.receive()
        if message["type"] == "websocket.disconnect":
            return

async def stream_market_data(websocket: WebSocket, manager: ConnectionManager,) -> None:
    queue = await manager.connect(websocket)
    sender = asyncio.create_task(send_market_snapshots(websocket, queue))
    receiver = asyncio.create_task(wait_for_disconnect(websocket))
    tasks = {sender, receiver}

    try:
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED,)
        for task in done:
            task.result()
    except (WebSocketDisconnect, OSError):
        logger.info("Client conneciton closed")

    finally:
        manager.disconnect(websocket)
        for task in tasks:
            task.cancel()

        await asyncio.gather(*tasks, return_exceptions=True,)

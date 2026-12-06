"""Stream live market updates to connected WebSocket clients"""

import asyncio
import logging 
from datetime import datetime
from typing import Literal

from fastapi import HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from .health import HealthResponse, get_system_health
from .market import MarketPriceResponse, MarketStatsResponse, get_market_price, get_market_stats
from .prediction import PredictionResponse, get_current_prediction

logger = logging.getLogger(__name__)

MARKET_UPDATE_INTERVAL = 1.0
HEALTH_UPDATE_INTERVAL = 5.0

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

async def send_price_update(websocket: WebSocket, symbol: str) -> None:
    try:
        price = await get_market_price(symbol)
        message = MarketPriceMessage(data=price)
    except HTTPException as error:
        message = StreamErrorMessage(source="market_price",detail=str(error.detail),)

    await websocket.send_json(message.model_dump(mode="json"))

async def send_stats_update(websocket: WebSocket, symbol: str) -> None:
    try:
        stats = await get_market_stats(symbol)
        message = MarketStatsMessage(data=stats)
    except HTTPException as error:
        message = StreamErrorMessage(source="market_stats", detail=str(error.detail),)

    await websocket.send_json(message.model_dump(mode="json"))

async def send_prediction_update(websocket: WebSocket, last_prediction_time: datetime | None) -> datetime | None:
    try:
        prediction = await asyncio.to_thread(get_current_prediction)
    except HTTPException as error:
        message = StreamErrorMessage(source="prediction",detail=str(error.detail),)
        await websocket.send_json(message.model_dump(mode="json"))
        return last_prediction_time

    if prediction.prediction_time == last_prediction_time:
        return last_prediction_time

    message = PredictionMessage(data=prediction)

    await websocket.send_json(message.model_dump(mode="json"))
    return prediction.prediction_time

async def send_health_update(websocket: WebSocket) -> None:
    health = await get_system_health()
    message = HealthMessage(data=health)
    await websocket.send_json(message.model_dump(mode="json"))

async def stream_market_data(websocket: WebSocket, symbol: str,) -> None:
    await websocket.accept()

    logger.info("Market WebSocket connected: %s", websocket.client,)

    loop = asyncio.get_running_loop()
    last_prediction_time: datetime | None = None
    next_health_update = loop.time()

    try:
        while True:
            started = loop.time()
            await send_price_update(websocket, symbol)
            await send_stats_update(websocket, symbol)
            last_prediction_time = await send_prediction_update(websocket, last_prediction_time)

            if loop.time() >= next_health_update:
                await send_health_update(websocket)

                next_health_update = loop.time() + HEALTH_UPDATE_INTERVAL

            elapsed = loop.time() - started
            delay = max(0.0, MARKET_UPDATE_INTERVAL - elapsed)
            await asyncio.sleep(delay)
    except WebSocketDisconnect:
        logger.info("Market WebSocket disconnected: %s", websocket.client)
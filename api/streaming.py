"""Stream live market updates to connected WebSocket clients"""

import asyncio
import logging 
from typing import Literal

from fastapi import HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from .market import MarketPriceResponse, get_market_price

logger = logging.getLogger(__name__)

PRICE_UPDATE_INTERVAL = 1.0

class MarketPriceMessage(BaseModel):
    type: Literal["market_price"] = "market_price"
    data: MarketPriceResponse

class StreamErrorMessage(BaseModel):
    type: Literal["error"] = "error"
    source: Literal["market_price"] = "market_price"
    detail: str

async def send_price_update(websocket: WebSocket, symbol: str) -> None:
    try:
        price = await get_market_price(symbol)
    except HTTPException as error:
        message = StreamErrorMessage(detail=str(error.detail),)
        await websocket.send_json(message.model_dump(mode="json"))
        return

    message = MarketPriceMessage(data=price)
    await websocket.send_json(message.model_dump(mode="json"))

async def stream_market_data(websocket: WebSocket, symbol: str,) -> None:
    await websocket.accept()

    logger.info("Market WebSocker connected: %s", websocket.client,)

    try:
        while True:
            await send_price_update(websocket, symbol)
            await asyncio.sleep(PRICE_UPDATE_INTERVAL)
    except WebSocketDisconnect:
        logger.info("Market WebSocket disconnected: %s", websocket.client)
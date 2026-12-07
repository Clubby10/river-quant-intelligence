"""Define the FastAPI application and its HTTP routes."""

import asyncio
from typing import Literal

from fastapi import FastAPI, Query, WebSocket
from contextlib import asynccontextmanager, suppress
import pykx as kx

from .connections import ConnectionManager
from .health import HealthResponse, SYMBOL, get_system_health
from .prediction import PredictionResponse, get_current_prediction
from .market import MarketPriceResponse, MarketStatsResponse, MarketHistoryResponse, get_market_price, get_market_stats, get_market_history
from .streaming import market_data_producer, stream_market_data

@asynccontextmanager
async def lifespan(app: FastAPI):
    kx.q(r"\l q/features.q")
    manager = ConnectionManager()
    app.state.connection_manager = manager

    producer = asyncio.create_task(market_data_producer(manager, SYMBOL), name="market-data-producer",)

    try:
        yield
    finally:
        producer.cancel()
        with suppress(asyncio.CancelledError):
            await producer

app = FastAPI(title="River Quant Intelligence", lifespan=lifespan)

@app.get("/health", response_model=HealthResponse)
async def get_health() -> HealthResponse:
    return await get_system_health()

@app.get("/prediction", response_model=PredictionResponse)
def get_prediction() -> PredictionResponse:
    return get_current_prediction()

@app.get("/market/price", response_model=MarketPriceResponse)
async def get_price(symbol: Literal["BTC/USD"] = "BTC/USD",) -> MarketPriceResponse:
    return await get_market_price(symbol)

@app.get("/market/stats", response_model=MarketStatsResponse)
async def get_stats(symbol: Literal["BTC/USD"] = "BTC/USD",) -> MarketStatsResponse:
    return await get_market_stats(symbol)

@app.get("/market/history", response_model=MarketHistoryResponse)
async def get_history(symbol: Literal["BTC/USD"] = "BTC/USD", seconds: int = Query(default=60,
                                                                                   ge=1,
                                                                                   le=3600,
                                                                                   description="Number of completed seconds of market history")) -> MarketHistoryResponse:
    return await get_market_history(symbol, seconds)

@app.websocket("/ws/market")
async def market_stream(websocket: WebSocket, symbol: Literal["BTC/USD"] = "BTC/USD",) -> None:
    manager = websocket.app.state.connection_manager
    await stream_market_data(websocket, manager)
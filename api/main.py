"""Define the FastAPI application and its HTTP routes."""

from typing import Literal

from fastapi import FastAPI, Query, WebSocket
from pydantic import BaseModel
from contextlib import asynccontextmanager
import asyncio
import pykx as kx

from .health import ComponentStatus, check_market_data, check_prediction_engine
from .prediction import PredictionResponse, get_current_prediction
from .market import MarketPriceResponse, MarketStatsResponse, MarketHistoryResponse, get_market_price, get_market_stats, get_market_history
from .streaming import stream_market_data

@asynccontextmanager
async def lifespan(app: FastAPI):
    kx.q(r"\l q/features.q")
    yield

app = FastAPI(title="River Quant Intelligence", lifespan=lifespan)

class HealthResponse(BaseModel):
    market_feed: ComponentStatus
    database: ComponentStatus
    prediction_engine: ComponentStatus
    backend_api: ComponentStatus

@app.get("/health", response_model=HealthResponse)
async def get_health() -> HealthResponse:
    database, market_feed = await check_market_data()
    prediction_engine = await asyncio.to_thread(check_prediction_engine)

    return HealthResponse(
        market_feed=market_feed,
        database=database,
        prediction_engine=prediction_engine,
        backend_api="healthy",
    )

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
    await stream_market_data(websocket, symbol)
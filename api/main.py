from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="River Quant Intelligence")

ComponentStatus = Literal["healthy", "unhealthy", "unknown"]

class HealthResponse(BaseModel):
    market_feed: ComponentStatus
    database: ComponentStatus
    prediction_engine: ComponentStatus
    backend_api: ComponentStatus

@app.get("/health", response_model=HealthResponse)
def get_health() -> HealthResponse:
    return HealthResponse(
        market_feed="unknown",
        database="unknown",
        prediction_engine="unknown",
        backend_api="healthy",
    )
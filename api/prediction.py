"""Read the current BTC/USD forecast from the live prediction log."""

import json
import logging
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import AwareDatetime, BaseModel, Field, ValidationError

from .health import PREDICTION_LOG, SYMBOL

logger = logging.getLogger(__name__)

class Probabilities(BaseModel):
    up: float = Field(ge=0, le=1)
    neutral: float = Field(ge=0, le=1)
    down: float = Field(ge=0, le=1)

class PredictionResponse(BaseModel):
    symbol: str
    direction: Literal["Up", "Neutral", "Down"]
    probabilities: Probabilities
    prediction_time: AwareDatetime
    horizon_end: AwareDatetime

def read_latest_payload() -> str | None:
    if not PREDICTION_LOG.is_file():
        return None

    uri = f"{PREDICTION_LOG.as_uri()}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=1.0)) as connection:
        row = connection.execute(
            """
            SELECT payload
            FROM predictions
            WHERE sym = ?
            ORDER BY prediction_time DESC, rowid DESC
            LIMIT 1
            """,
            (SYMBOL,),
        ).fetchone()

    return row[0] if row is not None else None

def get_current_prediction() -> PredictionResponse:
    try:
        payload = read_latest_payload()
    except sqlite3.Error as error:
        logger.exception("Could not read the prediction log")
        raise HTTPException(503, "Prediction log is unavailable") from error

    if payload is None:
        raise HTTPException(503, "Waiting for the first BTC/USD prediction")

    try:
        record = json.loads(payload)
        directions = {"up": "Up", "unchanged": "Neutral", "down": "Down"}

        prediction = PredictionResponse(
            symbol=record["sym"],
            direction=directions[record["predictedClass"]],
            probabilities=Probabilities(
                up=record["prob_up"],
                neutral=record["prob_unchanged"],
                down=record["prob_down"],
            ),
            prediction_time=record["predictionTime"],
            horizon_end=record["horizonEnd"],
        )

    except (KeyError, TypeError, json.JSONDecodeError, ValidationError) as error:
        logger.exception("Invalid prediction payload")
        raise HTTPException(500, "Stored prediction has an invalid format") from error

    now = datetime.now(timezone.utc)
    if not prediction.prediction_time <= now < prediction.horizon_end:
        raise HTTPException(503, "No active BTC/USD forecast")

    return prediction
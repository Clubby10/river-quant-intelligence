"""Generate and persist predictions from live RDB reature rows"""

import argparse
from contextlib import closing, suppress
import hashlib
import json
import logging
import os
from pathlib import Path
import sqlite3
import time

import pandas as pd 
import pykx as kx
from pykx.exceptions import QError

from config import settings

from .dataset import PROJECT_ROOT
from .predict import MarketPredictor

LOGGER = logging.getLogger(__name__)

POLL_SECONDS = settings.inference.poll_seconds
MAX_DECISION_LAG = pd.Timedelta(seconds=settings.inference.max_lag_seconds)
DEFAULT_MODEL = settings.inference.model

DEFAULT_LOG = settings.paths.prediction_log

def open_prediction_log(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(path, timeout=5.0)

    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS PREDICTIONS (
            model_sha256 TEXT NOT NULL,
            sym TEXT NOT NULL,
            prediction_time TEXT NOT NULL,
            payload TEXT NOT NULL,
            PRIMARY KEY (model_sha256, sym, prediction_time)
        )
        """
    ) 

    connection.commit()
    return connection

def store_prediction(connection: sqlite3.Connection, prediction: pd.DataFrame, model_hash: str, processing_ms: float, decision_lag_ms: float) -> bool:
    record = json.loads(
        prediction.iloc[0].to_json(date_format="iso", date_unit="ns",)
    )

    record["modelSha256"] = model_hash
    record["processingMs"] = processing_ms
    record["decisionLagMs"] = decision_lag_ms

    payload = json.dumps(record, allow_nan=False)

    with connection:
        cursor = connection.execute(
            """
            INSERT INTO predictions ( model_sha256, sym, prediction_time, payload)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(model_sha256, sym, prediction_time) DO NOTHING
            """, (
                model_hash,
                record["sym"],
                record["predictionTime"],
                payload,
            ),
        )

    return cursor.rowcount == 1

def read_features(handle, predictor: MarketPredictor, target: pd.Timedelta, ) -> pd.DataFrame:
    q_time = kx.TimestampAtom(target.tz_localize(None).to_datetime64())

    return kx.q(
        """
        {[h;s;t;a]
            .features.rdbMarketFeatures[
                h;
                s;
                t;
                t+0D00:00:01;
                a]
        }
        """,
        handle,
        kx.SymbolAtom(predictor.symbol),
        q_time,
        kx.TimespanAtom(predictor.max_quote_age),
    ).pd()

def process_target(handle, predictor: MarketPredictor, database: sqlite3.Connection, model_hash: str, target: pd.Timestamp) -> None:
    started = time.perf_counter()

    rows = read_features(handle, predictor, target)

    if len(rows) != 1:
        raise RuntimeError("Expected exactly one live feature row")

    returned_time = pd.to_datetime(rows["predictionTime"].iloc[0], utc=True)

    if returned_time != target:
        raise RuntimeError("q returned an unexpected prediction timestamp")

    if not rows["featuresReady"].fillna(False).all():
        LOGGER.info("Skipped %s: feature history is not ready", target)
        return

    now= pd.Timestamp.now(tz="UTC")
    lag = now - target

    if not pd.Timedelta(0) <= lag <= MAX_DECISION_LAG:
        LOGGER.info("Skupped %s: feature request was delayed", target)
        return

    quote_time = pd.to_datetime(rows["quoteReceiveTime"].iloc[0],utc=True)
    quote_age = now - quote_time

    if pd.isna(quote_time) or not (pd.Timedelta(0) <= quote_age <= pd.Timedelta(predictor.max_quote_age)):
        LOGGER.info("Skipped %s: selected quote is stale", target)
        return

    try:
        prediction = predictor.predict(rows, live=True)
    except (OSError, ValueError) as error:
        LOGGER.warning("Skipping prediction at %s: %s", target, error)
        return

    finished = pd.Timestamp.now(tz="UTC")
    lag = finished - target

    if not pd.Timedelta(0) <= lag <= MAX_DECISION_LAG or finished >= target + predictor.horizon:
        LOGGER.info("Skipped %s: prediction finished too late", target)
        return

    processing_ms = (time.perf_counter() - started) * 1000

    inserted = store_prediction(database, 
                                prediction,
                                model_hash,
                                processing_ms=round(processing_ms, 3),
                                decision_lag_ms=round(lag.total_seconds() * 1000, 3),)

    if inserted:
        LOGGER.info(
            "Saved %s, %s | processing=%.1f ms | lag=%.1f ms",
            target.isoformat(),
            prediction["predictedClass"].iloc[0],
            processing_ms,
            lag.total_seconds() * 1000,
        )

def run_live(handle, predictor: MarketPredictor, database: sqlite3.Connection, model_hash: str,) -> None:
    last_attempted = None

    while True:
        latest_complete_second = pd.Timestamp.now(tz="UTC").floor("s") - pd.Timedelta(seconds=1)
        target = latest_complete_second.floor(pd.Timedelta(predictor.horizon))

        if last_attempted is None or target > last_attempted:
            last_attempted = target

            process_target(
                handle,
                predictor,
                database,
                model_hash,
                target
            )

        time.sleep(POLL_SECONDS)

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path, nargs="?", default=DEFAULT_MODEL)
    parser.add_argument("--port", type=int, default=settings.network.rdb_port)
    parser.add_argument("--log", type=Path, default=DEFAULT_LOG)
    args = parser.parse_args()

    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    os.chdir(PROJECT_ROOT)

    predictor = MarketPredictor(args.model)

    with args.model.open("rb") as stream:
        model_hash = hashlib.file_digest(stream, "sha256").hexdigest()

    kx.q(r"\l q/features.q")

    handle = None

    with closing(open_prediction_log(args.log)) as database:
        try:
            handle = kx.q(
                "{hopen (hsym x;5000)}",
                kx.SymbolAtom(f"{settings.network.host}:{args.port}"),
            )

            LOGGER.info(
                "Live inference started: model=%s symbol=%s",
                predictor.model_version,
                predictor.symbol,
            )

            run_live(handle, predictor, database, model_hash)

        except KeyboardInterrupt:
            LOGGER.info("Live inference stopped")

        finally:
            if handle is not None:
                with suppress(QError):
                    kx.q("hclose", handle)


if __name__ == "__main__":
    main()

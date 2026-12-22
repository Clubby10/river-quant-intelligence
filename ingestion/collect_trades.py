"""Collect Kraken trades into rotated logs with health and gap tracking."""

import asyncio
import json
import os
import sys
import threading
from datetime import datetime, timezone

os.environ["PYKX_THREADING"] = "1"

import pykx as kx

from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from config import settings

from .backlog_writer import run_writer
from .exchange_messages import extract_trades
from .rejections import RejectionLog
from .health import IngestionHealth, report_health
from .exchange_gaps import ExchangeGapTracker
from .log_rotation import DEFAULT_MAX_BYTES, RotatingJsonlWriter
from .collect_quotes import collect_quotes, report_quote_health
from . import collect_quotes as quote_feed
from .quote_writer import run_quote_writer

WEBSOCKET_URL = settings.exchange.url
SYMBOL = settings.exchange.symbol

CRYPTO, CURRENCY = SYMBOL.split("/")

OUTPUT_PATH = settings.paths.data_dir / "raw" / f"{CRYPTO.lower()}_{CURRENCY.lower()}_trades.jsonl"
EXCHANGE_REJECTION_PATH = (settings.paths.data_dir / "rejected" / "exchange_messages.jsonl")
GAP_PATH = settings.paths.data_dir / "gaps" / "exchange_gaps.jsonl"

INITIAL_RETRY_DELAY = settings.ingestion.retry_seconds
MAX_RETRY_DELAY = settings.ingestion.max_retry_seconds
TRADE_LOG_MAX_BYTES = DEFAULT_MAX_BYTES

async def collect_trades(health: IngestionHealth) -> None:
    output = RotatingJsonlWriter(OUTPUT_PATH, max_bytes=TRADE_LOG_MAX_BYTES)
    trade_count = 0
    retry_delay = INITIAL_RETRY_DELAY
    rejections = RejectionLog(EXCHANGE_REJECTION_PATH)
    gaps = ExchangeGapTracker(GAP_PATH, SYMBOL)
    last_message_at: str | None = None

    gaps.begin("collector_started")

    def on_subscribed() -> None:
        gaps.mark_restored()
        health.set_connection_state("exchange", "connected")

    subscription = {
        "method": "subscribe",
        "params": {
            "channel": "trade",
            "symbol": [SYMBOL],
            "snapshot": False,
        }
    }

    print(f"Writing rotated trade logs for {OUTPUT_PATH.name}")
    print("CTRL + C to stop")

    try:
        while True:
            health.set_connection_state("exchange", "connecting")
            try:
                async with connect(
                    WEBSOCKET_URL,
                    open_timeout=settings.ingestion.open_timeout_seconds,
                    close_timeout=settings.ingestion.close_timeout_seconds,
                ) as websocket:
                    await websocket.send(json.dumps(subscription))

                    async for raw_message in websocket:
                        received_at = datetime.now(timezone.utc).isoformat()
                        last_message_at = received_at
                        rejected_before = rejections.count
                        records = extract_trades(raw_message, received_at, SYMBOL, rejections, on_subscribed=on_subscribed,)
                        health.record_exchange_rejections(rejections.count - rejected_before)

                        try:
                            for record in records:
                                output.write(record)
                                trade_count += 1
                                health.record_collected()
                        except (OSError, ValueError) as error:
                            raise RuntimeError(f"Failed to save trade to {OUTPUT_PATH}: {error}") from error

                        if records:
                            retry_delay = INITIAL_RETRY_DELAY


                    raise ConnectionError("The exchange closed the connection.")

            except (OSError, WebSocketException) as error:
                gaps.begin(reason=f"{type(error).__name__}: {error}", last_message_at=last_message_at,)
                health.set_connection_state("exchange", "retrying")
                print(f"\nConnection lost or unavailable: {error}. " f"Retrying in {retry_delay} seconds.", file=sys.stderr)

                await asyncio.sleep(retry_delay)

                retry_delay = min(retry_delay * 2, MAX_RETRY_DELAY)
    finally:
        health.set_connection_state("exchange", "stopped")
        gaps.begin(reason="collector_stopped", last_message_at=last_message_at)
        print(f"\n Collection ended. " f"Saved {trade_count:,} trades this run.")

async def main() -> None:
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    stop = threading.Event()
    health = IngestionHealth()
    quote_health = IngestionHealth()

    try:
        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(collect_trades(health), name="market-collector",)

            tasks.create_task(asyncio.to_thread(run_writer, OUTPUT_PATH, stop, health,), name="tickerplant-writer",)

            tasks.create_task(report_health(health, OUTPUT_PATH), name="health-reporter",)

            tasks.create_task(collect_quotes(quote_health), name="quote-collector",)

            tasks.create_task(asyncio.to_thread(run_quote_writer, quote_feed.OUTPUT_PATH, stop, quote_health), name="quote-tickerplant-writer",)

            tasks.create_task(report_quote_health(quote_health), name="quote-health-reporter",)

    finally:
        stop.set()

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Stopped by user.")
    except Exception as error:
        print(f"Ingestion stopped: {error}", file=sys.stderr)
        raise
    finally:
        kx.shutdown_thread()

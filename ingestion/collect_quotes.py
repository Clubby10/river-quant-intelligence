"""Collect Kraken best bid/ask observations into rotated JSONL logs."""

import asyncio
import json
import sys

from datetime import datetime, timezone
from time import monotonic

from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from config import settings

from .exchange_gaps import ExchangeGapTracker
from .health import IngestionHealth
from .quote_messages import extract_quotes
from .rejections import RejectionLog
from .log_rotation import DEFAULT_MAX_BYTES, RotatingJsonlWriter, list_log_files

WEBSOCKET_URL = settings.exchange.url
SYMBOL = settings.exchange.symbol

OUTPUT_PATH = settings.paths.data_dir / "raw" / "btc_usd_quotes.jsonl"
REJECTION_PATH = (
    settings.paths.data_dir / "rejected" / "quote_messages.jsonl"
)
GAP_PATH = settings.paths.data_dir / "gaps" / "quote_gaps.jsonl"

QUOTE_LOG_MAX_BYTES = DEFAULT_MAX_BYTES
INITIAL_RETRY_DELAY = settings.ingestion.retry_seconds
MAX_RETRY_DELAY = settings.ingestion.max_retry_seconds

async def collect_quotes(health: IngestionHealth) -> None:
    output = RotatingJsonlWriter(
        OUTPUT_PATH,
        max_bytes=QUOTE_LOG_MAX_BYTES,
    )
    rejections = RejectionLog(REJECTION_PATH)
    gaps = ExchangeGapTracker(GAP_PATH, SYMBOL)

    retry_delay = INITIAL_RETRY_DELAY
    last_quote_at: str | None = None
    quote_count = 0

    subscription = {
        "method": "subscribe",
        "params": {
            "channel": "ticker",
            "symbol": [SYMBOL],
            "event_trigger": "bbo",
            "snapshot": True,
        },
    }

    gaps.begin("quote_collector_started")

    try:
        while True:
            health.set_connection_state("exchange", "connecting")
            subscribed = False

            def on_subscribed() -> None:
                nonlocal subscribed
                subscribed = True
                print(f"Subscribed to {SYMBOL} best bid/ask.", flush=True)

            try:
                async with connect(
                    WEBSOCKET_URL,
                    open_timeout=settings.ingestion.open_timeout_seconds,
                    close_timeout=settings.ingestion.close_timeout_seconds,
                ) as websocket:
                    await websocket.send(json.dumps(subscription))

                    async for raw_message in websocket:
                        received_at = datetime.now(timezone.utc).isoformat()
                        rejected_before = rejections.count

                        records = extract_quotes(
                            raw_message,
                            received_at,
                            SYMBOL,
                            rejections,
                            on_subscribed=on_subscribed,
                        )

                        health.record_exchange_rejections(rejections.count - rejected_before)

                        if records and not subscribed:
                            raise RuntimeError("Received quotes before subscription acknowledgement.")

                        try:
                            for record in records:
                                output.write(record)
                                health.record_collected()
                                quote_count += 1

                        except (OSError, ValueError) as error:
                            raise RuntimeError(f"Failed to save quote to {OUTPUT_PATH}: {error}") from error

                        if records:
                            last_quote_at = received_at
                            gaps.mark_restored()
                            health.set_connection_state("exchange","connected",)
                            retry_delay = INITIAL_RETRY_DELAY

                    raise ConnectionError(
                        "The exchange closed the quote connection."
                    )

            except (OSError, WebSocketException) as error:
                gaps.begin(reason=f"{type(error).__name__}: {error}", last_message_at=last_quote_at,)
                health.set_connection_state("exchange", "retrying")

                print(
                    f"Quote connection unavailable: {error}. "
                    f"Retrying in {retry_delay}s.",
                    file=sys.stderr,
                    flush=True,
                )

                await asyncio.sleep(retry_delay)
                retry_delay = min(retry_delay * 2, MAX_RETRY_DELAY,)

    finally:
        health.set_connection_state("exchange", "stopped")
        gaps.begin(reason="quote_collector_stopped", last_message_at=last_quote_at,)
        print(f"Quote collection ended. Saved {quote_count:,} observations.", flush=True,)

async def report_quote_health( health: IngestionHealth, interval: float = 5.0,) -> None:
    if interval <= 0:
        raise ValueError("Reporting interval must be positive.")

    previous_time = monotonic()
    previous_count = health.snapshot().collected

    while True:
        await asyncio.sleep(interval)

        now = monotonic()
        snapshot = health.snapshot()
        rate = ((snapshot.collected - previous_count) / (now - previous_time))

        last_quote = ("never" if snapshot.last_trade_at is None else f"{now - snapshot.last_trade_at:.1f}s ago")

        total_bytes = sum(path.stat().st_size for path in list_log_files(OUTPUT_PATH))
        remaining_bytes = max(0, total_bytes - snapshot.writer_offset,)

        print(
            f"[quotes] collected={snapshot.collected:,} "
            f"rate={rate:.1f}/s "
            f"accepted={snapshot.accepted:,} "
            f"exchange_rejected={snapshot.exchange_rejected:,} "
            f"writer_rejected={snapshot.writer_rejected:,} "
            f"replay_remaining={remaining_bytes:,}B "
            f"exchange={snapshot.exchange_state} "
            f"tp={snapshot.database_state} "
            f"reconnects={snapshot.exchange_reconnects}/"
            f"{snapshot.database_reconnects} "
            f"last_quote={last_quote}",
            flush=True,
        )

        previous_time = now
        previous_count = snapshot.collected
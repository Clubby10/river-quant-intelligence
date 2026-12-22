"""Replay and follow trade logs, reconnecting to the tickerplant."""

import threading
from pathlib import Path
from time import monotonic

import pykx as kx
from pykx.exceptions import QError

from config import settings

from .health import IngestionHealth
from .replay_cursor import pending_lines
from .q_writer import (
    ACCEPT_TRADE,
    Q_HOST,
    Q_PORT,
    check_acknowledgement,
)
from .rejections import RejectionLog
from .trade_types import to_q_row

INITIAL_RETRY_DELAY = settings.ingestion.retry_seconds
MAX_RETRY_DELAY = settings.ingestion.max_retry_seconds
POLL_INTERVAL = settings.ingestion.poll_seconds
QUERY_TIMEOUT = settings.ingestion.query_timeout_seconds

def is_connection_failure(error: Exception) -> bool:
    if isinstance(error, (ConnectionError, TimeoutError)):
        return True

    if isinstance(error, (QError, RuntimeError)):
        message = str(error).lower()

        return (message.startswith(("hop.", "recv.", "send."))
                or message.startswith("failed to send query on ipc socket:")
                or "query timed out" in message
                or "closed ipc connection" in message
                or "connection closed" in message)

    return False

def follow_file(connection: kx.SyncQConnection, path: Path, stop: threading.Event, health: IngestionHealth,) -> None:
    rejections = RejectionLog()

    for source_path, position, stream_offset, line in pending_lines(connection, path, stop, POLL_INTERVAL, health):

        if stop.is_set():
            break

        if not line.strip():
            health.record_writer_progress(stream_offset, "blank")
            continue

        record = rejections.parse(line, source_path, position)

        if record is None:
            health.record_writer_progress(stream_offset, "rejected")
            continue

        result = connection(ACCEPT_TRADE, to_q_row(record))
        check_acknowledgement(result)
        health.record_writer_progress(stream_offset, "accepted")

def _run_writer(input_path: Path, stop: threading.Event, health: IngestionHealth, *, follow=None) -> None:
    retry_delay = INITIAL_RETRY_DELAY

    while not stop.is_set():
        attempt_started = monotonic()
        health.set_connection_state("database", "connecting")

        try:
            with kx.SyncQConnection(
                host=Q_HOST,
                port=Q_PORT,
                timeout=QUERY_TIMEOUT,
                connection_timeout=settings.ingestion.connect_timeout_seconds,
                reconnection_attempts=-1,
            ) as connection:
                journal_count = connection(".tp.logCount").py()
                health.set_connection_state("database", "connected")
                print(f"\nWriter connected to tickerplant. Active journal entries: {journal_count:,}. Checking saved replay position.", flush=True)

                follower = follow_file if follow is None else follow
                follower(connection, input_path, stop, health)

                print("\nWriter stopped. Recorded events remain in JSONL.", flush=True)
                return

        except (OSError, QError, RuntimeError) as error:
            if not is_connection_failure(error):
                raise

            health.set_connection_state("database", "retrying")

            if stop.is_set():
                print("\nWriter stopped. Recorded trades remain in JSONL.", flush=True)
                return

            if monotonic() - attempt_started >= 30:
                retry_delay = INITIAL_RETRY_DELAY

            print(f"\nTickerplant unavailable: {error}. " f"Retrying in {retry_delay}s; collection continues.", flush=True)

            if stop.wait(retry_delay):
                return

            retry_delay = min(retry_delay * 2, MAX_RETRY_DELAY)

def run_writer(input_path: Path, stop: threading.Event, health: IngestionHealth, *, follow=None) -> None:
    try:
        _run_writer(input_path, stop, health, follow=follow,)
    finally:
        health.set_connection_state("database", "stopped")
        kx.core.m9()

"""Replay and follow saved quote observations into the ticker plant"""

"""Replay and follow saved quote observations into the tickerplant."""

import threading
from pathlib import Path

import pykx as kx

from .backlog_writer import POLL_INTERVAL, run_writer
from .health import IngestionHealth
from .replay_cursor import pending_lines
from .q_writer import check_acknowledgement
from .quote_types import to_q_quote_row
from .quote_validation import validate_quote
from .rejections import RejectionLog

PROJECT_ROOT = Path(__file__).resolve().parents[1]
REJECTION_PATH = PROJECT_ROOT / "data" / "rejected" / "quotes.jsonl"

ACCEPT_QUOTE = ".tp.acceptQuote"

def follow_quotes(connection: kx.SyncQConnection, path: Path, stop: threading.Event, health: IngestionHealth,) -> None:
    rejections = RejectionLog(REJECTION_PATH, validator=validate_quote,)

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

        result = connection(ACCEPT_QUOTE, to_q_quote_row(record))
        check_acknowledgement(result)
        health.record_writer_progress(stream_offset, "accepted")


def run_quote_writer(input_path: Path, stop: threading.Event, health: IngestionHealth,) -> None:
    run_writer(input_path, stop, health, follow=follow_quotes,)
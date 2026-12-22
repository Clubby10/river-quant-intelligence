"""Replay saved Kraken trade logs through the tickerplant."""

from pathlib import Path
from collections.abc import Iterator

import pykx as kx

from config import settings

from .q_writer import ACCEPT_TRADE, Q_HOST, Q_PORT, check_acknowledgement
from .trade_types import to_q_row
from .rejections import RejectionLog
from .log_rotation import list_log_files

BATCH_SIZE = 1_000

INPUT_PATH = settings.paths.data_dir / "raw" / "btc_usd_trades.jsonl"

def iter_batches(path: Path, batch_size: int, rejections: RejectionLog) -> Iterator[list[kx.List]]:
    if batch_size < 1:
        raise ValueError("Batch size must be at least 1.")

    batch = []

    with path.open("rb") as source:
        while True:
            offset = source.tell()
            raw = source.readline()

            if not raw:
                break

            if not raw.endswith(b"\n"):
                raise ValueError(f"Incomplete trailing record in {path} " f"at byte offset {offset}")

            if not raw.strip():
                continue

            record = rejections.parse(raw, path, offset)

            if record is None:
                continue

            batch.append(to_q_row(record))
            
            if len(batch) >= batch_size:
                yield batch
                batch = []

    if batch:
        yield batch

def iter_log_batches(base_path: Path, batch_size: int, rejections: RejectionLog,) -> Iterator[list[kx.List]]:
    if batch_size < 1:
        raise ValueError("Batch size must be atleast 1.")
    
    paths = list_log_files(base_path)

    if not paths:
        raise FileNotFoundError(f"No trade logs found for {base_path}")
    
    for path in paths:
        print(f"Replaying {path.name}", flush=True)
        yield from iter_batches(path, batch_size, rejections)

def main() -> None:
    accepted = 0
    rejections = RejectionLog()

    with kx.SyncQConnection(
        host=Q_HOST,
        port=Q_PORT,
        timeout=settings.ingestion.query_timeout_seconds,
        connection_timeout=settings.ingestion.connect_timeout_seconds,
        reconnection_attempts=-1,
    ) as connection:
        journal_count = connection(".tp.logCount").py()

        print(f"Connected to tickerplant. Active journal entries: {journal_count:,}", flush=True)

        for batch_number, batch in enumerate(iter_log_batches(INPUT_PATH, BATCH_SIZE, rejections), start=1):
            for row in batch:
                result = connection(ACCEPT_TRADE, row)
                check_acknowledgement(result)
                accepted += 1

            print(f"Batch {batch_number}: accepted={accepted:,}", flush=True)
            
        print("\nReplay complete.")
        print(f"Acknowledged submissions: {accepted:,}")
        print(f"Rejected records: {rejections.count:,}")

if __name__ == "__main__":
    main()

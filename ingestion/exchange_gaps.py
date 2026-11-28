"""Persist potential exchange data gaps and subscription restoration events."""

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
from typing import BinaryIO

class ExchangeGapTracker:
    def __init__(self, path: Path, symbol: str) -> None:
        self.path = path
        self.symbol = symbol
        self._open_gap_id: str | None = None

        if not self.path.exists():
            return

        with self.path.open("r+b") as source:
            while True:
                offset = source.tell()
                raw = source.readline()

                if not raw:
                    break

                if not raw.endswith(b"\n"):
                    self._quarantine_tail(source, offset, raw)
                    break

                if not raw.strip():
                    continue
                
                event = json.loads(raw.decode("utf-8"))

                if event["exchange"] != "kraken" or event["symbol"] != self.symbol:
                    continue

                if event["event"] == "gap_opened":
                    self._open_gap_id = event["gap_id"]
                elif event["event"] == "subscription_restored" and event["gap_id"] == self._open_gap_id:
                    self._open_gap_id = None

    def _quarantine_tail(self, source: BinaryIO, offset: int, raw: bytes,) -> None:
        quarantine_path = self.path.with_name(f"{self.path.name}.partial-{uuid4().hex}.bin")

        try:
            with quarantine_path.open("xb") as output:
                output.write(raw)
                output.flush()
                os.fsync(output.fileno())

            source.seek(offset)
            source.truncate()
            source.flush()
            os.fsync(source.fileno())

        except OSError as error:
            raise RuntimeError(f"Could not recover the incomplete tail of {self.path}: {error}") from error
        
        print(f"Recovered incomplete gap log tail at byte {offset}. " f"Preserved bytes in {quarantine_path}", file=sys.stderr)

    def _append(self, event: dict) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)

            with self.path.open("a", encoding="utf-8") as output:
                output.write(json.dumps(event, allow_nan=False) + "\n")
                output.flush()
                os.fsync(output.fileno())

        except OSError as error:
            raise RuntimeError(f"Could not persist exchange gap event to {self.path}: {error}") from error
        
    def begin(self, reason: str, last_message_at: str | None = None,) -> None:
        if self._open_gap_id is not None:
            return
        
        gap_id = str(uuid4())

        self._append({
            "event": "gap_opened",
            "gap_id": gap_id,
            "exchange": "kraken",
            "symbol": self.symbol,
            "detected_at": datetime.now(timezone.utc).isoformat(),
            "last_message_at": last_message_at,
            "reason": reason,
            "missing_data_status": "unverified",
        })

        self._open_gap_id = gap_id


    def mark_restored(self) -> None:
        if self._open_gap_id is None:
            return
        
        self._append({
            "event": "subscription_restored",
            "gap_id": self._open_gap_id,
            "exchange": "kraken",
            "symbol": self.symbol,
            "restored_at": datetime.now(timezone.utc).isoformat(),
            "missing_data_status": "unverified",
        })

        self._open_gap_id = None
"""Parse trade records and log rejected input before continuing"""

import base64
import json
from datetime import datetime, timezone
from pathlib import Path
from collections.abc import Callable

from .trade_validation import validate_trade
from .log_rotation import DEFAULT_MAX_BYTES, RotatingJsonlWriter

PROJECT_ROOT = Path(__file__).resolve().parents[1]
REJECTION_PATH = PROJECT_ROOT / "data" / "rejected" / "trades.jsonl"

class RejectionLog:
    def __init__(self, path: Path = REJECTION_PATH, *, max_bytes: int = DEFAULT_MAX_BYTES, validator: Callable[[object], None] = validate_trade,) -> None:
        self.path = path
        self.count = 0
        self._validator = validator
        self._writer = RotatingJsonlWriter(path, max_bytes=max_bytes, allow_oversized=True)

    def write(self, raw: bytes, source: str, reason: str, *, offset: int | None = None, item_index: int | None = None) -> None:
        entry = {
            "rejected_at": datetime.now(timezone.utc).isoformat(),
            "source": source,
            "byte_offset": offset,
            "item_index": item_index,
            "reason": reason,
            "raw_text": raw.decode("utf-8", errors="replace"),
            "raw_base64": base64.b64encode(raw).decode("ascii"),
        }

        try:
            self._writer.write(entry)
        except OSError as error:
            raise RuntimeError(f"Could not write rejection log {self.path}: {error}") from error
        
        self.count += 1

    def parse(self, raw: bytes, source: Path, offset: int,) -> dict | None:
        try:
            record = json.loads(raw.decode("utf-8"))
            self._validator(record)
        except (UnicodeError, ValueError) as error:
            self.write (raw, str(source.resolve()), str(error), offset=offset)
            return None
        
        return record
import json
import threading
from unittest.mock import Mock

import pytest

from ingestion.health import IngestionHealth
from ingestion.quote_messages import normalize_quote

pytestmark = [pytest.mark.pykx, pytest.mark.q]


def test_blank_malformed_and_accepted_quote_progress(tmp_path, monkeypatch, qdb):
    from ingestion import quote_writer as writer

    path = tmp_path / "quotes.jsonl"
    stamp = "2025-01-01T12:00:00Z"
    quote = normalize_quote(
        {
            "symbol": "BTC/USD",
            "timestamp": stamp,
            "bid": 100,
            "ask": 101,
            "bid_qty": 1,
            "ask_qty": 0.4,
        },
        stamp,
        "snapshot",
    )
    raw = json.dumps(quote).encode()
    entries = [(path, 0, 1, b"\n"), (path, 1, 3, b"{\n"), (path, 3, 3 + len(raw), raw)]
    monkeypatch.setattr(writer, "pending_lines", lambda *args: iter(entries))
    monkeypatch.setattr(writer, "REJECTION_PATH", tmp_path / "bad.jsonl")
    health = IngestionHealth()

    def accept(query, row):
        assert query == ".tp.acceptQuote"
        assert qdb(".rqi.insertQuote", row).py() == 1
        return Mock(py=lambda: True)

    writer.follow_quotes(accept, path, threading.Event(), health)
    assert health.snapshot().writer_offset == 3 + len(raw)
    assert health.snapshot().accepted == health.snapshot().writer_rejected == 1
    assert qdb("first quotes`ask").py() == 101

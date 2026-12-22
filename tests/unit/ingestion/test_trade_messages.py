import base64
import json

import pytest

from ingestion.exchange_messages import extract_trades
from ingestion.log_rotation import list_log_files
from ingestion.rejections import RejectionLog
from ingestion.trade_validation import validate_trade


def test_valid_trade(trade):
    validate_trade(trade)


@pytest.mark.parametrize(
    "raw",
    [
        "not JSON",
        "[]",
        "null",
        '{"channel":"trade","type":"update","data":{}}',
        '{"channel":"trade","type":"update"}',
        '{"channel":"trade","type":"invalid","data":[]}',
        '{"channel":"trade","type":"update","data":[NaN]}',
    ],
)
def test_malformed_envelopes_are_logged(tmp_path, raw):
    log = RejectionLog(tmp_path / "rejected.jsonl")
    assert extract_trades(raw, "2026-11-28T12:00:00Z", "BTC/USD", log) == []
    assert log.count == 1


@pytest.mark.parametrize(
    "field,value",
    [
        ("price", "NaN"),
        ("price", "Infinity"),
        ("price", "1e999"),
        ("quantity", "1e-999"),
        ("quantity", "0"),
        ("price", True),
        ("trade_id", True),
        ("trade_id", 1.5),
        ("trade_id", 2**63 - 1),
        ("symbol", "ETH/USD"),
        ("side", "invalid"),
        ("exchange_timestamp", "2026-02-30T12:00:00Z"),
        ("exchange_timestamp", "2026-11-28T12:00:00"),
    ],
)
def test_invalid_values(trade, field, value):
    with pytest.raises(ValueError):
        validate_trade(trade | {field: value})


@pytest.mark.parametrize("raw", [b"not JSON\n", b"[]\n", b"\xff\n"])
def test_rejection_preserves_bytes(tmp_path, raw):
    log = RejectionLog(tmp_path / "rejected.jsonl")
    assert log.parse(raw, tmp_path / "input.jsonl", 42) is None
    entry = json.loads(list_log_files(log.path)[0].read_text())
    assert base64.b64decode(entry["raw_base64"]) == raw
    assert entry["byte_offset"] == 42
    assert log.count == 1


def test_oversized_rejection_then_valid_record(tmp_path, trade):
    log = RejectionLog(tmp_path / "rejected.jsonl", max_bytes=1024)
    raw = b"x" * 4096 + b"\n"
    assert log.parse(raw, tmp_path / "input", 0) is None
    assert log.parse(json.dumps(trade).encode(), tmp_path / "input", len(raw)) == trade
    log.parse(b"bad\n", tmp_path / "input", 9000)
    files = list_log_files(log.path)
    assert len(files) == 2
    assert files[0].stat().st_size > 1024
    assert files[1].stat().st_size <= 1024
    assert base64.b64decode(json.loads(files[0].read_text())["raw_base64"]) == raw


def test_bad_trade_does_not_discard_valid_siblings(tmp_path):
    log = RejectionLog(tmp_path / "rejected.jsonl")
    good = {
        "symbol": "BTC/USD",
        "trade_id": 1,
        "timestamp": "2026-11-28T12:00:00Z",
        "price": 95000,
        "qty": 0.002,
        "side": "buy",
    }
    bad = {key: value for key, value in good.items() if key != "price"}
    message = {
        "channel": "trade",
        "type": "update",
        "data": [good, bad, 42, good | {"trade_id": 2}],
    }
    records = extract_trades(
        json.dumps(message), "2026-11-28T12:00:01Z", "BTC/USD", log
    )
    assert [record["trade_id"] for record in records] == [1, 2]
    assert log.count == 2


def test_only_valid_acknowledgement_calls_callback(tmp_path):
    log = RejectionLog(tmp_path / "rejected.jsonl")
    calls = []

    def parse(message):
        return extract_trades(
            json.dumps(message),
            "2026-11-28T12:00:00Z",
            "BTC/USD",
            log,
            on_subscribed=lambda: calls.append(True),
        )

    parse({"channel": "heartbeat"})
    parse({"method": "subscribe", "success": True, "result": {}})
    assert calls == []
    parse(
        {
            "method": "subscribe",
            "success": True,
            "result": {"channel": "trade", "symbol": "BTC/USD"},
        }
    )
    assert calls == [True]
    with pytest.raises(RuntimeError, match="Subscription failed"):
        parse({"method": "subscribe", "success": False, "error": "invalid"})


def test_rejection_disk_failure_is_not_silently_skipped(tmp_path, monkeypatch):
    log = RejectionLog(tmp_path / "rejected.jsonl")

    def fail(_):
        raise OSError("disk full")

    monkeypatch.setattr(log._writer, "write", fail)
    with pytest.raises(RuntimeError, match="disk full"):
        log.parse(b"bad\n", tmp_path / "input", 0)
    assert log.count == 0


from hypothesis import given
from hypothesis import strategies as st

from ingestion.trade_validation import validate_positive_number, validate_timestamp


@given(st.floats(allow_nan=True, allow_infinity=True))
def test_only_positive_finite_q_prices(value):
    import math

    if math.isfinite(value) and value > 0:
        validate_positive_number(str(value), "price")
    else:
        with pytest.raises(ValueError):
            validate_positive_number(str(value), "price")


@pytest.mark.parametrize(
    "stamp",
    [
        "2026-10-10T00:00:00.1234567890Z",
        "2026-10-10T00:00:00+02:00",
        "1500-01-01T00:00:00Z",
        "2300-01-01T00:00:00Z",
        None,
    ],
)
def test_invalid_timestamp_precision_zone_or_range(stamp):
    with pytest.raises(ValueError):
        validate_timestamp(stamp, "exchange_timestamp")

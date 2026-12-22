"""Quote validation, persistence and collector failure handling."""

import asyncio
import json
from uuid import UUID

import pytest

import ingestion.collect_quotes as collector
from ingestion.health import IngestionHealth
from ingestion.log_rotation import list_log_files
from ingestion.quote_messages import extract_quotes, normalize_quote
from ingestion.quote_validation import validate_quote
from ingestion.rejections import RejectionLog

STAMP = "2026-11-30T12:00:00.123456789Z"
RECEIVED = "2026-11-30T12:00:00.124000+00:00"
QUOTE = {
    "symbol": "BTC/USD",
    "timestamp": STAMP,
    "bid": 95000,
    "ask": 95002,
    "bid_qty": 0.4,
    "ask_qty": 0.7,
}
ACK = {
    "method": "subscribe",
    "success": True,
    "result": {"channel": "ticker", "symbol": "BTC/USD"},
}


def message(rows=None, kind="update"):
    return json.dumps(
        {"channel": "ticker", "type": kind, "data": [QUOTE] if rows is None else rows}
    )


def entries(path):
    return [
        json.loads(line)
        for file in list_log_files(path)
        for line in file.read_text().splitlines()
    ]


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    import socket

    def blocked(*args, **kwargs):
        raise AssertionError("No live network allowed in quote tests")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)
    monkeypatch.setattr(collector, "OUTPUT_PATH", tmp_path / "quotes.jsonl")
    monkeypatch.setattr(collector, "REJECTION_PATH", tmp_path / "rejected.jsonl")
    monkeypatch.setattr(collector, "GAP_PATH", tmp_path / "gaps.jsonl")


@pytest.mark.parametrize("kind", ["snapshot", "update"])
def test_normalization_and_persisted_identity(kind):
    record = normalize_quote(QUOTE, RECEIVED, kind)
    validate_quote(record)
    assert record["is_snapshot"] is (kind == "snapshot")
    assert record["exchange_timestamp"] == STAMP
    assert record["received_timestamp"] == RECEIVED
    assert UUID(record["quote_id"]).int != 0
    assert json.loads(json.dumps(record))["quote_id"] == record["quote_id"]
    assert normalize_quote(QUOTE, RECEIVED, kind)["quote_id"] != record["quote_id"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("bid", "NaN"),
        ("ask", "Infinity"),
        ("bid", True),
        ("bid", 0),
        ("bid_quantity", -1),
        ("ask_quantity", "1e-999"),
        ("bid", 95003),
        ("quote_id", "bad"),
        ("quote_id", "00000000-0000-0000-0000-000000000000"),
        ("quote_id", 1),
        ("is_snapshot", 1),
        ("symbol", "ETH/USD"),
        ("exchange_timestamp", "2026-02-30T12:00:00Z"),
        ("received_timestamp", "2026-11-30T12:00:00"),
    ],
)
def test_invalid_normalized_quotes(field, value):
    record = normalize_quote(QUOTE, RECEIVED, "update")
    with pytest.raises(ValueError):
        validate_quote(record | {field: value})


@pytest.mark.parametrize(
    "raw",
    [
        b"bad",
        b"\xff",
        b"[]",
        b"null",
        b'{"channel":"ticker","data":[]}',
        b'{"channel":"ticker","type":"update","data":{}}',
        b'{"channel":"ticker","type":"update","data":[]}',
        b'{"channel":"ticker","type":"update","data":[NaN]}',
    ],
)
def test_malformed_messages_logged(tmp_path, raw):
    log = RejectionLog(tmp_path / "reject.jsonl")
    assert extract_quotes(raw, RECEIVED, "BTC/USD", log) == []
    assert log.count == 1


def test_siblings_precision_and_acknowledgements(tmp_path):
    log = RejectionLog(tmp_path / "reject.jsonl")
    raw = message([QUOTE, 42, QUOTE | {"ask": -1}, QUOTE]).replace(
        "95000", "95000.123456789123"
    )
    rows = extract_quotes(raw, RECEIVED, "BTC/USD", log)
    assert len(rows) == 2 and log.count == 2
    assert rows[0]["bid"] == "95000.123456789123"
    called = []
    assert (
        extract_quotes(
            json.dumps(ACK),
            RECEIVED,
            "BTC/USD",
            log,
            on_subscribed=lambda: called.append(True),
        )
        == []
    )
    assert called == [True]
    with pytest.raises(RuntimeError, match="subscription failed"):
        extract_quotes(
            json.dumps(ACK | {"success": False, "error": "denied"}),
            RECEIVED,
            "BTC/USD",
            log,
        )
    for channel in ["heartbeat", "status"]:
        assert (
            extract_quotes(json.dumps({"channel": channel}), RECEIVED, "BTC/USD", log)
            == []
        )
    assert log.count == 2


class Socket:
    def __init__(self, stream):
        self.stream = stream

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def send(self, raw):
        params = json.loads(raw)["params"]
        assert params == {
            "channel": "ticker",
            "symbol": ["BTC/USD"],
            "event_trigger": "bbo",
            "snapshot": True,
        }

    def __aiter__(self):
        return self.stream()


def test_rotation_reconnect_and_gap_restoration(monkeypatch):
    health = IngestionHealth()
    attempts = []
    waits = []

    async def first():
        yield json.dumps(ACK)
        assert health.snapshot().exchange_state == "connecting"
        assert [x["event"] for x in entries(collector.GAP_PATH)] == ["gap_opened"]
        yield message(kind="snapshot")
        yield message([QUOTE | {"ask": -1}])
        yield message()

    async def second():
        yield json.dumps(ACK)
        assert entries(collector.GAP_PATH)[-1]["event"] == "gap_opened"
        yield message(kind="snapshot")
        raise asyncio.CancelledError

    def connect(*args, **kwargs):
        attempts.append(True)
        assert len(attempts) <= 2
        return Socket(first if len(attempts) == 1 else second)

    async def sleep(delay):
        waits.append(delay)

    monkeypatch.setattr(collector, "connect", connect)
    monkeypatch.setattr(collector.asyncio, "sleep", sleep)
    monkeypatch.setattr(collector, "QUOTE_LOG_MAX_BYTES", 500)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(collector.collect_quotes(health))
    records = entries(collector.OUTPUT_PATH)
    assert len(records) == 3
    assert len(list_log_files(collector.OUTPUT_PATH)) == 3
    assert len({r["quote_id"] for r in records}) == 3
    assert [r["is_snapshot"] for r in records] == [True, False, True]
    assert waits == [collector.INITIAL_RETRY_DELAY]
    assert health.snapshot().collected == 3
    assert health.snapshot().exchange_rejected == 1
    assert health.snapshot().exchange_reconnects == 1
    assert health.snapshot().exchange_state == "stopped"
    assert [e["event"] for e in entries(collector.GAP_PATH)] == [
        "gap_opened",
        "subscription_restored",
        "gap_opened",
        "subscription_restored",
        "gap_opened",
    ]


@pytest.mark.parametrize("failure", ["disk", "before_ack", "subscription"])
def test_fatal_failures_stop_without_reconnect(monkeypatch, failure):
    health = IngestionHealth()
    calls = []

    async def stream():
        if failure == "subscription":
            yield json.dumps(ACK | {"success": False})
        elif failure == "before_ack":
            yield message()
        else:
            yield json.dumps(ACK)
            yield message()

    def connect(*args, **kwargs):
        calls.append(True)
        assert len(calls) == 1
        return Socket(stream)

    monkeypatch.setattr(collector, "connect", connect)
    if failure == "disk":

        class BrokenWriter:
            def __init__(self, *args, **kwargs):
                pass

            def write(self, record):
                raise OSError("simulated disk full")

        monkeypatch.setattr(collector, "RotatingJsonlWriter", BrokenWriter)
    with pytest.raises(RuntimeError):
        asyncio.run(collector.collect_quotes(health))
    assert calls == [True]
    assert health.snapshot().collected == 0
    assert health.snapshot().exchange_state == "stopped"
    assert [e["event"] for e in entries(collector.GAP_PATH)] == ["gap_opened"]


@pytest.mark.pykx
def test_combined_taskgroup_stops_quote_and_trade_collection(tmp_path, monkeypatch):
    pytest.importorskip("pykx")
    import ingestion.collect_trades as combined

    observed = {}

    async def quote_stream():
        yield json.dumps(ACK)
        yield message(kind="snapshot")
        observed["saved"].set()
        await asyncio.Event().wait()

    monkeypatch.setattr(collector, "connect", lambda *a, **k: Socket(quote_stream))
    monkeypatch.setattr(combined, "OUTPUT_PATH", tmp_path / "trades.jsonl")

    async def trades(health):
        try:
            await asyncio.Event().wait()
        finally:
            observed["trade_stopped"] = True

    async def reporter(*args):
        await asyncio.Event().wait()

    def writer(path, stop, health):
        observed["stop"] = stop
        assert stop.wait(5), "Writer was not stopped"

    monkeypatch.setattr(combined, "collect_trades", trades)
    monkeypatch.setattr(combined, "report_health", reporter)
    monkeypatch.setattr(combined, "run_writer", writer)
    monkeypatch.setattr(combined, "run_quote_writer", writer)

    async def check():
        observed["saved"] = asyncio.Event()
        task = asyncio.create_task(combined.main())
        try:
            await asyncio.wait_for(observed["saved"].wait(), 2)
        finally:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task

    asyncio.run(check())
    assert observed["stop"].is_set()
    assert observed["trade_stopped"]
    assert len(entries(collector.OUTPUT_PATH)) == 1
    assert entries(collector.GAP_PATH)[-1]["reason"] == "quote_collector_stopped"


def test_quote_health_report(monkeypatch, capsys):
    health = IngestionHealth()
    health.record_collected(2)
    health.record_exchange_rejections(1)
    calls = []

    async def sleep(delay):
        calls.append(delay)
        if len(calls) > 1:
            raise asyncio.CancelledError

    monkeypatch.setattr(collector.asyncio, "sleep", sleep)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(collector.report_quote_health(health))
    output = capsys.readouterr().out
    assert "[quotes] collected=2" in output and "rejected=1" in output
    with pytest.raises(ValueError):
        asyncio.run(collector.report_quote_health(health, 0))

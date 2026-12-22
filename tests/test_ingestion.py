"""Ingestion regression suite. (CODEX)

Run: .venv/bin/python -m pytest tests/test_ingestion.py -q
Uses temporary files, simulated transports, and an isolated embedded q database.
No live Kraken connection or external q server is required. PyKX tests require
an available embedded-q license; they are explicitly skipped if unavailable.
"""
import os
import sys
import base64
import json
import threading
from concurrent.futures import ThreadPoolExecutor

os.environ["PYKX_THREADING"] = "1"

import pytest


@pytest.fixture
def trade():
    return {
        "exchange": "kraken", "symbol": "BTC/USD", "trade_id": 123,
        "exchange_timestamp": "2026-11-28T12:00:00.123456789Z",
        "received_timestamp": "2026-11-28T12:00:00.124000+00:00",
        "price": "95000.0", "quantity": "0.002", "side": "buy",
    }


@pytest.fixture(scope="session", autouse=True)
def close_pykx_thread():
    yield
    if "pykx" in sys.modules:
        sys.modules["pykx"].shutdown_thread()


from ingestion.exchange_messages import extract_trades
from ingestion.log_rotation import list_log_files
from ingestion.rejections import RejectionLog
from ingestion.trade_validation import validate_trade
import ingestion.log_rotation as rotation
from ingestion.exchange_gaps import ExchangeGapTracker
from ingestion.health import IngestionHealth


def test_valid_trade(trade):
    validate_trade(trade)


@pytest.mark.parametrize("raw", [
    "not JSON", "[]", "null", '{"channel":"trade","type":"update","data":{}}',
    '{"channel":"trade","type":"update"}', '{"channel":"trade","type":"invalid","data":[]}',
    '{"channel":"trade","type":"update","data":[NaN]}',
])
def test_malformed_envelopes_are_logged(tmp_path, raw):
    log = RejectionLog(tmp_path / "rejected.jsonl")
    assert extract_trades(raw, "2026-11-28T12:00:00Z", "BTC/USD", log) == []
    assert log.count == 1


@pytest.mark.parametrize("field,value", [
    ("price", "NaN"), ("price", "Infinity"), ("price", "1e999"),
    ("quantity", "1e-999"), ("quantity", "0"), ("price", True),
    ("trade_id", True), ("trade_id", 1.5), ("trade_id", 2**63-1),
    ("symbol", "ETH/USD"), ("side", "invalid"),
    ("exchange_timestamp", "2026-02-30T12:00:00Z"),
    ("exchange_timestamp", "2026-11-28T12:00:00"),
])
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
    good = dict(symbol="BTC/USD", trade_id=1, timestamp="2026-11-28T12:00:00Z",
                price=95000, qty=0.002, side="buy")
    bad = {key: value for key, value in good.items() if key != "price"}
    message = {"channel": "trade", "type": "update", "data": [good, bad, 42, good | {"trade_id": 2}]}
    records = extract_trades(json.dumps(message), "2026-11-28T12:00:01Z", "BTC/USD", log)
    assert [record["trade_id"] for record in records] == [1, 2]
    assert log.count == 2


def test_only_valid_acknowledgement_calls_callback(tmp_path):
    log = RejectionLog(tmp_path / "rejected.jsonl")
    calls = []
    def parse(message):
        return extract_trades(json.dumps(message), "2026-11-28T12:00:00Z", "BTC/USD", log,
                              on_subscribed=lambda: calls.append(True))
    parse({"channel": "heartbeat"})
    parse({"method": "subscribe", "success": True, "result": {}})
    assert calls == []
    parse({"method": "subscribe", "success": True, "result": {"channel": "trade", "symbol": "BTC/USD"}})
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



def test_rotation_restart_and_legacy_order(tmp_path):
    base = tmp_path / "trades.jsonl"
    base.write_text('{"id": 0}\n')
    writer = rotation.RotatingJsonlWriter(base, max_bytes=20)
    for number in range(1, 6):
        writer.write({"id": number})
    rotation.RotatingJsonlWriter(base, max_bytes=20).write({"id": 6})
    files = rotation.list_log_files(base)
    assert files[0] == base
    assert all(path.stat().st_size <= 20 for path in files[1:])
    assert [json.loads(line)["id"] for path in files for line in path.read_text().splitlines()] == list(range(7))


def test_rotation_rejects_double_encoded_input(tmp_path):
    writer = rotation.RotatingJsonlWriter(tmp_path / "trades.jsonl")
    with pytest.raises(TypeError):
        writer.write(json.dumps({"id": 1}))
    assert rotation.list_log_files(writer.base_path) == []


def test_strict_size_limit_and_incomplete_tail(tmp_path):
    base = tmp_path / "trades.jsonl"
    writer = rotation.RotatingJsonlWriter(base, max_bytes=20)
    with pytest.raises(ValueError):
        writer.write({"payload": "x" * 100})
    writer.write({"id": 1})
    with rotation.list_log_files(base)[0].open("ab") as output:
        output.write(b'{"id":')
    with pytest.raises(RuntimeError, match="Incomplete"):
        rotation.RotatingJsonlWriter(base)


def test_live_rotation_race_retains_last_old_record(tmp_path, monkeypatch):
    base = tmp_path / "trades.jsonl"
    base.write_bytes(b'{"id": 1}\n')
    stop = threading.Event()
    reader = rotation.follow_log_lines(base, stop)
    assert json.loads(next(reader)[3])["id"] == 1
    writer = rotation.RotatingJsonlWriter(base, max_bytes=10)
    discover = rotation.list_log_files
    def raced_discovery(path):
        with base.open("ab") as output:
            output.write(b'{"id": 2}\n')
        writer.write({"id": 3})
        monkeypatch.setattr(rotation, "list_log_files", discover)
        return discover(path)
    monkeypatch.setattr(rotation, "list_log_files", raced_discovery)
    assert json.loads(next(reader)[3])["id"] == 2
    assert json.loads(next(reader)[3])["id"] == 3
    writer.write({"id": 4})
    item = next(reader)
    assert json.loads(item[3])["id"] == 4
    assert item[2] == sum(path.stat().st_size for path in discover(base))
    stop.set()
    assert list(reader) == []


def test_gap_tail_recovery_retains_open_gap(tmp_path):
    path = tmp_path / "gaps.jsonl"
    tracker = ExchangeGapTracker(path, "BTC/USD")
    tracker.begin("disconnect")
    original = path.read_bytes()
    tracker.begin("retry")
    assert path.read_bytes() == original
    partial = b'{"event":'
    with path.open("ab") as output:
        output.write(partial)
    restored = ExchangeGapTracker(path, "BTC/USD")
    assert path.read_bytes() == original
    assert next(tmp_path.glob("*.bin")).read_bytes() == partial
    restored.mark_restored()
    events = [json.loads(line) for line in path.read_text().splitlines()]
    assert len(events) == 2
    assert events[0]["gap_id"] == events[1]["gap_id"]
    assert events[1]["missing_data_status"] == "unverified"


def test_gap_complete_corruption_not_truncated(tmp_path):
    path = tmp_path / "gaps.jsonl"
    path.write_bytes(b"bad JSON\n")
    with pytest.raises(json.JSONDecodeError):
        ExchangeGapTracker(path, "BTC/USD")
    assert path.read_bytes() == b"bad JSON\n"


def test_health_concurrency_reconnects_and_snapshot_copy():
    health = IngestionHealth()
    def update():
        for _ in range(1000):
            health.record_collected()
    with ThreadPoolExecutor(max_workers=4) as pool:
        for result in [pool.submit(update) for _ in range(4)]:
            result.result()
    assert health.snapshot().collected == 4000
    health.set_connection_state("database", "connected")
    health.record_writer_progress(50, "accepted")
    health.set_connection_state("database", "retrying")
    assert health.snapshot().writer_offset == 0
    health.set_connection_state("database", "connected")
    snapshot = health.snapshot()
    assert snapshot.database_reconnects == 1
    snapshot.collected = -1
    assert health.snapshot().collected == 4000


# Real q expressions run only in this Python process, never against port 5001.
@pytest.fixture
def qdb(monkeypatch):
    from pathlib import Path
    import pykx as kx

    if not kx.licensed:
        pytest.skip("Embedded q license required for real-q integration tests")

    q_directory = Path(__file__).resolve().parents[1] / "q"
    monkeypatch.chdir(q_directory.parent)
    kx.q((q_directory / "schema.q").read_text())
    kx.q.system.load("q/updates.q")

    try:
        yield kx.q
    finally:
        kx.q("trades:0#trades")


@pytest.fixture
def qtp(qdb):
    """Simulate TP acknowledgements; run real q duplicate checks downstream.

    This fixture does not exercise journal disk writes or asynchronous IPC.
    Those are checked separately using isolated TP/RDB processes.
    """
    import pykx as kx
    class Tickerplant:
        def __init__(self):
            self.journal = []
        def __call__(self, query, *args):
            from ingestion.replay_cursor import JOURNAL
            if query == JOURNAL:
                return kx.toq([kx.SymbolAtom("trades.log"), len(self.journal), 123])
            if query == ".tp.logCount":
                return kx.LongAtom(len(self.journal))
            if query == ".tp.acceptTrade":
                self.journal.append(args[0])
                qdb(".rqi.insertTrade", args[0])
                return kx.BooleanAtom(True)
            raise AssertionError(f"Unexpected tickerplant query: {query}")
    return Tickerplant()


@pytest.fixture(autouse=True)
def block_network(monkeypatch, tmp_path):
    import socket
    import ingestion.collect_quotes as quotes
    import ingestion.collect_trades as combined
    monkeypatch.setattr(combined, "run_quote_writer", lambda path, stop, health: stop.wait())
    monkeypatch.setattr(quotes, "OUTPUT_PATH", tmp_path / "quotes.jsonl")
    monkeypatch.setattr(quotes, "REJECTION_PATH", tmp_path / "quote_rejections.jsonl")
    monkeypatch.setattr(quotes, "GAP_PATH", tmp_path / "quote_gaps.jsonl")
    def unavailable_quotes(*args, **kwargs):
        raise ConnectionRefusedError("Quote feed unavailable in trade-only test")
    monkeypatch.setattr(quotes, "connect", unavailable_quotes)
    def blocked(*args, **kwargs):
        raise AssertionError("Tests must not connect to external services")
    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)


def read_entries(base):
    return [json.loads(line) for path in rotation.list_log_files(base)
            for line in path.read_text().splitlines()]


def test_active_partial_line_waits_until_completed(tmp_path):
    base = tmp_path / "trades.jsonl"
    base.write_bytes(b'{"id":')
    class CompleteOnWait(threading.Event):
        def wait(self, timeout=None):
            with base.open("ab") as output:
                output.write(b' 1}\n')
            return False
    stop = CompleteOnWait()
    reader = rotation.follow_log_lines(base, stop)
    item = next(reader)
    assert item[1] == 0
    assert item[2] == base.stat().st_size
    assert json.loads(item[3]) == {"id": 1}
    stop.set()
    assert list(reader) == []


def test_closed_partial_segment_fails_instead_of_skipping(tmp_path):
    base = tmp_path / "trades.jsonl"
    base.write_bytes(b'{"id":')
    rotation.RotatingJsonlWriter(base).write({"id": 2})
    with pytest.raises(RuntimeError, match="Incomplete"):
        next(rotation.follow_log_lines(base, threading.Event()))


def test_empty_stream_can_stop_without_files(tmp_path):
    class StopOnWait(threading.Event):
        def wait(self, timeout=None):
            self.set()
            return True
    assert list(rotation.follow_log_lines(tmp_path / "missing.jsonl", StopOnWait())) == []


def test_gap_quarantine_failure_preserves_original_log(tmp_path, monkeypatch):
    from pathlib import Path
    path = tmp_path / "gaps.jsonl"
    tracker = ExchangeGapTracker(path, "BTC/USD")
    tracker.begin("disconnect")
    with path.open("ab") as output:
        output.write(b'{"event":')
    original = path.read_bytes()
    real_open = Path.open
    def fail_quarantine(self, mode="r", *args, **kwargs):
        if mode == "xb":
            raise OSError("disk full")
        return real_open(self, mode, *args, **kwargs)
    monkeypatch.setattr(Path, "open", fail_quarantine)
    with pytest.raises(RuntimeError, match="recover"):
        ExchangeGapTracker(path, "BTC/USD")
    assert path.read_bytes() == original


def test_health_report_sums_all_segments(tmp_path, monkeypatch, capsys):
    import asyncio
    import ingestion.health as module
    base = tmp_path / "trades.jsonl"
    base.write_bytes(b'{"id": 0}\n')
    rotation.RotatingJsonlWriter(base).write({"id": 1})
    health = IngestionHealth()
    health.record_writer_progress(base.stat().st_size, "accepted")
    count = 0
    async def one_interval(_):
        nonlocal count
        count += 1
        if count > 1:
            raise asyncio.CancelledError
    monkeypatch.setattr(module.asyncio, "sleep", one_interval)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(module.report_health(health, base))
    output = capsys.readouterr().out
    assert "replay_remaining=10B" in output
    assert "accepted=1" in output
    assert "tp=starting" in output
    assert "last_trade=never" in output


def test_taskgroup_failure_signals_worker_stop(tmp_path, monkeypatch):
    import asyncio
    import ingestion.collect_trades as collector
    observed = {}
    async def collect(health):
        try:
            await asyncio.Event().wait()
        finally:
            observed["collector_cancelled"] = True
    async def report(*args):
        await asyncio.Event().wait()
    def fail_writer(source, stop, health):
        observed["stop"] = stop
        raise RuntimeError("simulated fatal writer failure")
    monkeypatch.setattr(collector, "OUTPUT_PATH", tmp_path / "trades.jsonl")
    monkeypatch.setattr(collector, "collect_trades", collect)
    monkeypatch.setattr(collector, "report_health", report)
    monkeypatch.setattr(collector, "run_writer", fail_writer)
    with pytest.raises(ExceptionGroup) as caught:
        asyncio.run(collector.main())
    assert any("simulated fatal" in str(error) for error in caught.value.exceptions)
    assert observed["stop"].is_set()
    assert observed["collector_cancelled"]


def test_replay_segments_rejections_and_idempotence(tmp_path, trade, qdb, qtp):
    from ingestion.import_trades import iter_log_batches
    from ingestion.q_writer import ACCEPT_TRADE
    base = tmp_path / "trades.jsonl"
    base.write_text(json.dumps(trade) + "\n")
    writer = rotation.RotatingJsonlWriter(base, max_bytes=600)
    for record in (trade, trade | {"trade_id": 124, "price": "-1"},
                   trade | {"trade_id": 125}, trade | {"trade_id": 126}):
        writer.write(record)
    def replay():
        rejected = RejectionLog(tmp_path / "rejected.jsonl")
        batches = list(iter_log_batches(base, 2, rejected))
        assert all(0 < len(batch) <= 2 for batch in batches)
        accepted = sum(qtp(ACCEPT_TRADE, row).py() for batch in batches for row in batch)
        assert rejected.count == 1
        return accepted
    assert replay() == 4
    assert replay() == 4
    assert len(qtp.journal) == 8
    assert qdb("exec tradeId from trades").py() == [123, 125, 126]


def test_interrupted_replay_resumes_without_duplicates(tmp_path, trade, qdb, qtp):
    from ingestion.import_trades import iter_log_batches
    from ingestion.q_writer import ACCEPT_TRADE
    writer = rotation.RotatingJsonlWriter(tmp_path / "trades.jsonl", max_bytes=400)
    for number in range(1, 5):
        writer.write(trade | {"trade_id": number})
    rejected = RejectionLog(tmp_path / "rejected.jsonl")
    batches = iter_log_batches(writer.base_path, 1, rejected)
    qtp(ACCEPT_TRADE, next(batches)[0])
    batches.close()  # Simulates stopping after the first acknowledged batch.
    accepted = sum(qtp(ACCEPT_TRADE, row).py()
                for batch in iter_log_batches(writer.base_path, 2, rejected) for row in batch)
    assert accepted == 4
    assert len(qtp.journal) == 5
    assert qdb("exec tradeId from trades").py() == [1, 2, 3, 4]


def test_missing_replay_stream_reports_not_found(tmp_path):
    from ingestion.import_trades import iter_log_batches
    with pytest.raises(FileNotFoundError):
        list(iter_log_batches(tmp_path / "missing.jsonl", 10,
                              RejectionLog(tmp_path / "rejected.jsonl")))


def test_replay_incomplete_tail_is_not_silently_accepted(tmp_path, trade):
    from ingestion.import_trades import iter_batches
    source = tmp_path / "input.jsonl"
    source.write_text(json.dumps(trade))
    with pytest.raises(ValueError, match="Incomplete"):
        list(iter_batches(source, 10, RejectionLog(tmp_path / "rejected.jsonl")))


@pytest.mark.parametrize("error,expected", [
    (ConnectionRefusedError(), True), (TimeoutError(), True),
    (RuntimeError("Failed to send query on IPC socket: broken pipe"), True),
    (RuntimeError("Attempted to use a closed IPC connection"), True),
    (RuntimeError("Query timed out"), True),
    (RuntimeError("invalid schema"), False), (PermissionError("disk"), False),
])
def test_retry_classification(error, expected):
    from ingestion.backlog_writer import is_connection_failure
    assert is_connection_failure(error) is expected


@pytest.mark.parametrize("message", ["type", "length", "trades", "nosocket"])
def test_q_programming_errors_are_not_retried(message):
    from pykx.exceptions import QError
    from ingestion.backlog_writer import is_connection_failure
    assert not is_connection_failure(QError(message))


def test_writer_reconnects_after_lost_ack(tmp_path, monkeypatch, trade, qdb, qtp, capsys):
    import ingestion.backlog_writer as worker
    from ingestion.q_writer import ACCEPT_TRADE
    base = tmp_path / "trades.jsonl"
    log = rotation.RotatingJsonlWriter(base, max_bytes=400)
    for number in (1, 2, 3):
        log.write(trade | {"trade_id": number})
    health = IngestionHealth()
    waits = []
    class Stop(threading.Event):
        def wait(self, timeout=None):
            waits.append((timeout, health.snapshot().database_state))
            return self.is_set()
    stop = Stop()
    state = {"lost_ack": False, "connections": 0}
    class Connection:
        def __init__(self, **kwargs):
            state["connections"] += 1
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def __call__(self, query, *args):
            result = qtp(query, *args)
            if query == ACCEPT_TRADE:
                if not state["lost_ack"]:
                    state["lost_ack"] = True
                    raise RuntimeError("Failed to send query on IPC socket: broken pipe")
                if args[0][5].py() == 3:
                    stop.set()
            return result
    monkeypatch.setattr(worker.kx, "SyncQConnection", Connection)
    monkeypatch.setattr(worker, "RejectionLog", lambda: RejectionLog(tmp_path / "rejected.jsonl"))
    worker._run_writer(base, stop, health)
    assert state["connections"] == 2
    assert waits == [(worker.INITIAL_RETRY_DELAY, "retrying")]
    assert qdb("exec tradeId from trades").py() == [1, 2, 3]
    assert health.snapshot().accepted == 3
    assert len(qtp.journal) == 4  # Includes the submission whose reply was lost.
    assert health.snapshot().database_reconnects == 1
    assert health.snapshot().writer_offset == sum(p.stat().st_size for p in rotation.list_log_files(base))
    assert not (tmp_path / "snapshot").exists()
    assert "Saved snapshot" not in capsys.readouterr().out


def test_backoff_is_capped_and_stop_interrupts_wait(tmp_path, monkeypatch):
    import ingestion.backlog_writer as worker
    health = IngestionHealth()
    delays = []
    class Stop(threading.Event):
        def wait(self, timeout=None):
            assert health.snapshot().database_state == "retrying"
            delays.append(timeout)
            if len(delays) == 8:
                self.set()
            return self.is_set()
    def unavailable(**kwargs):
        raise ConnectionRefusedError("q unavailable")
    monkeypatch.setattr(worker.kx, "SyncQConnection", unavailable)
    monkeypatch.setattr(worker, "INITIAL_RETRY_DELAY", 1)
    monkeypatch.setattr(worker, "MAX_RETRY_DELAY", 30)
    worker._run_writer(tmp_path / "input", Stop(), health)
    assert delays == [1, 2, 4, 8, 16, 30, 30, 30]


def test_async_q_writer_acknowledges_duplicates_and_counts_journal(trade, qdb, qtp):
    import asyncio
    from ingestion.q_writer import QWriter
    async def connection(query, *args):
        return qtp(query, *args)
    async def check():
        writer = QWriter(connection)
        assert await writer.write_trade(trade) is True
        assert await writer.write_trade(trade) is True
        assert await writer.journal_count() == 2
    asyncio.run(check())
    assert qdb("count trades").py() == 1


@pytest.mark.parametrize("reply", [False, 1, None, [True]])
def test_invalid_acknowledgement_does_not_advance_writer(
    tmp_path, monkeypatch, trade, qdb, reply
):
    import asyncio
    import pykx as kx
    import ingestion.backlog_writer as worker
    from ingestion.q_writer import ACCEPT_TRADE, QWriter

    base = tmp_path / "trades.jsonl"
    rotation.RotatingJsonlWriter(base).write(trade)
    health = IngestionHealth()
    health.record_writer_progress(7, "blank")
    calls = []

    def connection(query, *args):
        assert query == ACCEPT_TRADE
        calls.append(query)
        return kx.toq(reply)

    monkeypatch.setattr(worker, "RejectionLog", lambda: RejectionLog(tmp_path / "rejected.jsonl"))
    with pytest.raises(RuntimeError, match="did not acknowledge"):
        worker.follow_file(connection, base, threading.Event(), health)
    assert health.snapshot().writer_offset == 7
    assert health.snapshot().accepted == 0
    assert len(calls) == 1

    async def async_connection(query, *args):
        return connection(query, *args)

    with pytest.raises(RuntimeError, match="did not acknowledge"):
        asyncio.run(QWriter(async_connection).write_trade(trade))


def test_replay_main_uses_tickerplant_and_reports_acceptances(
    tmp_path, monkeypatch, trade, qdb, qtp, capsys
):
    import ingestion.import_trades as replay
    from config import settings

    base = tmp_path / "trades.jsonl"
    log = rotation.RotatingJsonlWriter(base, max_bytes=400)
    for number in (1, 1, 2):
        log.write(trade | {"trade_id": number})

    class Connection:
        def __init__(self, **kwargs):
            assert kwargs["port"] == settings.network.tp_port
            assert kwargs["timeout"] == settings.ingestion.query_timeout_seconds
            assert kwargs["connection_timeout"] == settings.ingestion.connect_timeout_seconds
            assert kwargs["reconnection_attempts"] == -1
        def __enter__(self):
            return qtp
        def __exit__(self, *args):
            return False

    monkeypatch.setattr(replay.kx, "SyncQConnection", Connection)
    monkeypatch.setattr(replay, "INPUT_PATH", base)
    monkeypatch.setattr(replay, "RejectionLog", lambda: RejectionLog(tmp_path / "rejected.jsonl"))
    replay.main()
    assert len(qtp.journal) == 3
    assert qdb("exec tradeId from trades").py() == [1, 2]
    output = capsys.readouterr().out
    assert "Acknowledged submissions: 3" in output
    assert output.count("Rejected records: 0") == 1


def test_connection_check_only_reads_journal_count(monkeypatch, qtp, capsys):
    import asyncio
    from contextlib import asynccontextmanager
    import ingestion.check_q_connection as check
    from ingestion.q_writer import QWriter

    calls = []
    async def connection(query, *args):
        calls.append(query)
        return qtp(query, *args)

    @asynccontextmanager
    async def open_writer():
        yield QWriter(connection)

    monkeypatch.setattr(check, "open_writer", open_writer)
    asyncio.run(check.main())
    assert calls == [".tp.logCount"]
    assert "Active journal entries: 0" in capsys.readouterr().out


def test_collector_to_rotation_replay_pipeline(tmp_path, monkeypatch, qdb, qtp):
    import asyncio
    import ingestion.collect_trades as collector
    from ingestion.import_trades import iter_log_batches
    from ingestion.q_writer import ACCEPT_TRADE
    base = tmp_path / "trades.jsonl"
    gaps = tmp_path / "gaps.jsonl"
    health = IngestionHealth()
    class Socket:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            return False
        async def send(self, raw):
            assert json.loads(raw)["params"]["symbol"] == ["BTC/USD"]
        def __aiter__(self):
            return self.messages()
        async def messages(self):
            yield json.dumps({"method":"subscribe", "success":True,
                              "result":{"channel":"trade", "symbol":"BTC/USD"}})
            yield "bad JSON"
            good = dict(symbol="BTC/USD", trade_id=1, timestamp="2026-11-28T12:00:00Z",
                        price=95000, qty=0.002, side="buy")
            yield json.dumps({"channel":"trade", "type":"update",
                              "data":[good, 42, good | {"trade_id":2}, good | {"trade_id":3}]})
            raise asyncio.CancelledError
    monkeypatch.setattr(collector, "OUTPUT_PATH", base)
    monkeypatch.setattr(collector, "GAP_PATH", gaps)
    monkeypatch.setattr(collector, "EXCHANGE_REJECTION_PATH", tmp_path / "exchange_rejected.jsonl")
    monkeypatch.setattr(collector, "TRADE_LOG_MAX_BYTES", 400)
    monkeypatch.setattr(collector, "connect", lambda *args, **kwargs: Socket())
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(collector.collect_trades(health))
    assert health.snapshot().collected == 3
    assert health.snapshot().exchange_rejected == 2
    assert health.snapshot().exchange_state == "stopped"
    assert len(rotation.list_log_files(base)) == 3
    records = read_entries(base)
    assert all(isinstance(record, dict) for record in records)
    rejected = RejectionLog(tmp_path / "replay_rejected.jsonl")
    for batch in iter_log_batches(base, 2, rejected):
        for row in batch:
            qtp(ACCEPT_TRADE, row)
    assert qdb("exec tradeId from trades").py() == [1, 2, 3]
    assert len(qtp.journal) == 3
    events = [json.loads(line) for line in gaps.read_text().splitlines()]
    assert [event["event"] for event in events] == ["gap_opened", "subscription_restored", "gap_opened"]


def test_collection_continues_while_database_is_unavailable(tmp_path, monkeypatch):
    """Run the actual TaskGroup and worker thread with a refused q connection."""
    import asyncio
    import ingestion.collect_trades as collector
    import ingestion.backlog_writer as worker
    base = tmp_path / "trades.jsonl"
    attempted = threading.Event()
    written = None
    observed = {}

    def unavailable(**kwargs):
        attempted.set()
        raise ConnectionRefusedError("simulated database outage")

    class Socket:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            return False
        async def send(self, message):
            pass
        def __aiter__(self):
            return self.messages()
        async def messages(self):
            yield json.dumps({"method": "subscribe", "success": True,
                              "result": {"channel": "trade", "symbol": "BTC/USD"}})
            assert await asyncio.to_thread(attempted.wait, 2)
            good = dict(symbol="BTC/USD", timestamp="2026-11-28T12:00:00Z",
                        price=95000, qty=0.002, side="buy")
            yield json.dumps({"channel": "trade", "type": "update",
                              "data": [good | {"trade_id": number} for number in (1, 2, 3)]})
            written.set()
            await asyncio.Event().wait()

    async def report(health, *args):
        observed["health"] = health
        await asyncio.Event().wait()

    monkeypatch.setattr(collector, "OUTPUT_PATH", base)
    monkeypatch.setattr(collector, "GAP_PATH", tmp_path / "gaps.jsonl")
    monkeypatch.setattr(collector, "EXCHANGE_REJECTION_PATH", tmp_path / "rejections.jsonl")
    monkeypatch.setattr(collector, "connect", lambda *args, **kwargs: Socket())
    monkeypatch.setattr(collector, "report_health", report)
    monkeypatch.setattr(worker.kx, "SyncQConnection", unavailable)

    async def check():
        nonlocal written
        written = asyncio.Event()
        task = asyncio.create_task(collector.main())
        try:
            await asyncio.wait_for(written.wait(), timeout=3)
            snapshot = observed["health"].snapshot()
            assert snapshot.collected == 3
            assert snapshot.accepted == 0
            assert snapshot.database_state in ("connecting", "retrying")
        finally:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task

    asyncio.run(check())
    assert [record["trade_id"] for record in read_entries(base)] == [1, 2, 3]
    assert observed["health"].snapshot().database_state == "stopped"

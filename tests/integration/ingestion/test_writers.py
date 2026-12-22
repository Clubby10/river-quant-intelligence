import threading

import pytest

import ingestion.log_rotation as rotation
from ingestion.health import IngestionHealth
from ingestion.rejections import RejectionLog

pytestmark = pytest.mark.pykx


@pytest.mark.parametrize(
    "error,expected",
    [
        (ConnectionRefusedError(), True),
        (TimeoutError(), True),
        (RuntimeError("Failed to send query on IPC socket: broken pipe"), True),
        (RuntimeError("Attempted to use a closed IPC connection"), True),
        (RuntimeError("Query timed out"), True),
        (RuntimeError("invalid schema"), False),
        (PermissionError("disk"), False),
    ],
)
def test_retry_classification(error, expected):
    from ingestion.backlog_writer import is_connection_failure

    assert is_connection_failure(error) is expected


@pytest.mark.parametrize("message", ["type", "length", "trades", "nosocket"])
def test_q_programming_errors_are_not_retried(message):
    from pykx.exceptions import QError

    from ingestion.backlog_writer import is_connection_failure

    assert not is_connection_failure(QError(message))


def test_writer_reconnects_after_lost_ack(
    tmp_path, monkeypatch, trade, qdb, qtp, capsys
):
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
                    raise RuntimeError(
                        "Failed to send query on IPC socket: broken pipe"
                    )
                if args[0][5].py() == 3:
                    stop.set()
            return result

    monkeypatch.setattr(worker.kx, "SyncQConnection", Connection)
    monkeypatch.setattr(
        worker, "RejectionLog", lambda: RejectionLog(tmp_path / "rejected.jsonl")
    )
    worker._run_writer(base, stop, health)
    assert state["connections"] == 2
    assert waits == [(worker.INITIAL_RETRY_DELAY, "retrying")]
    assert qdb("exec tradeId from trades").py() == [1, 2, 3]
    assert health.snapshot().accepted == 3
    assert len(qtp.journal) == 4  # Includes the submission whose reply was lost.
    assert health.snapshot().database_reconnects == 1
    assert health.snapshot().writer_offset == sum(
        p.stat().st_size for p in rotation.list_log_files(base)
    )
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

    monkeypatch.setattr(
        worker, "RejectionLog", lambda: RejectionLog(tmp_path / "rejected.jsonl")
    )
    with pytest.raises(RuntimeError, match="did not acknowledge"):
        worker.follow_file(connection, base, threading.Event(), health)
    assert health.snapshot().writer_offset == 7
    assert health.snapshot().accepted == 0
    assert len(calls) == 1

    async def async_connection(query, *args):
        return connection(query, *args)

    with pytest.raises(RuntimeError, match="did not acknowledge"):
        asyncio.run(QWriter(async_connection).write_trade(trade))

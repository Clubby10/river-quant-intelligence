import json
import threading

import pytest

import ingestion.log_rotation as rotation
from ingestion.health import IngestionHealth
from ingestion.rejections import RejectionLog

pytestmark = pytest.mark.pykx


def read_entries(base):
    return [
        json.loads(line)
        for path in rotation.list_log_files(base)
        for line in path.read_text().splitlines()
    ]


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
            yield json.dumps(
                {
                    "method": "subscribe",
                    "success": True,
                    "result": {"channel": "trade", "symbol": "BTC/USD"},
                }
            )
            yield "bad JSON"
            good = {
                "symbol": "BTC/USD",
                "trade_id": 1,
                "timestamp": "2026-11-28T12:00:00Z",
                "price": 95000,
                "qty": 0.002,
                "side": "buy",
            }
            yield json.dumps(
                {
                    "channel": "trade",
                    "type": "update",
                    "data": [good, 42, good | {"trade_id": 2}, good | {"trade_id": 3}],
                }
            )
            raise asyncio.CancelledError

    monkeypatch.setattr(collector, "OUTPUT_PATH", base)
    monkeypatch.setattr(collector, "GAP_PATH", gaps)
    monkeypatch.setattr(
        collector, "EXCHANGE_REJECTION_PATH", tmp_path / "exchange_rejected.jsonl"
    )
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
    assert [event["event"] for event in events] == [
        "gap_opened",
        "subscription_restored",
        "gap_opened",
    ]


def test_collection_continues_while_database_is_unavailable(tmp_path, monkeypatch):
    """Run the actual TaskGroup and worker thread with a refused q connection."""
    import asyncio

    import ingestion.backlog_writer as worker
    import ingestion.collect_trades as collector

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
            yield json.dumps(
                {
                    "method": "subscribe",
                    "success": True,
                    "result": {"channel": "trade", "symbol": "BTC/USD"},
                }
            )
            assert await asyncio.to_thread(attempted.wait, 2)
            good = {
                "symbol": "BTC/USD",
                "timestamp": "2026-11-28T12:00:00Z",
                "price": 95000,
                "qty": 0.002,
                "side": "buy",
            }
            yield json.dumps(
                {
                    "channel": "trade",
                    "type": "update",
                    "data": [good | {"trade_id": number} for number in (1, 2, 3)],
                }
            )
            written.set()
            await asyncio.Event().wait()

    async def report(health, *args):
        observed["health"] = health
        await asyncio.Event().wait()

    monkeypatch.setattr(collector, "OUTPUT_PATH", base)
    monkeypatch.setattr(collector, "GAP_PATH", tmp_path / "gaps.jsonl")
    monkeypatch.setattr(
        collector, "EXCHANGE_REJECTION_PATH", tmp_path / "rejections.jsonl"
    )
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

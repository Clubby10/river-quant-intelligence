import json

import pytest

import ingestion.log_rotation as rotation
from ingestion.rejections import RejectionLog

pytestmark = pytest.mark.pykx


def test_replay_segments_rejections_and_idempotence(tmp_path, trade, qdb, qtp):
    from ingestion.import_trades import iter_log_batches
    from ingestion.q_writer import ACCEPT_TRADE

    base = tmp_path / "trades.jsonl"
    base.write_text(json.dumps(trade) + "\n")
    writer = rotation.RotatingJsonlWriter(base, max_bytes=600)
    for record in (
        trade,
        trade | {"trade_id": 124, "price": "-1"},
        trade | {"trade_id": 125},
        trade | {"trade_id": 126},
    ):
        writer.write(record)

    def replay():
        rejected = RejectionLog(tmp_path / "rejected.jsonl")
        batches = list(iter_log_batches(base, 2, rejected))
        assert all(0 < len(batch) <= 2 for batch in batches)
        accepted = sum(
            qtp(ACCEPT_TRADE, row).py() for batch in batches for row in batch
        )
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
    accepted = sum(
        qtp(ACCEPT_TRADE, row).py()
        for batch in iter_log_batches(writer.base_path, 2, rejected)
        for row in batch
    )
    assert accepted == 4
    assert len(qtp.journal) == 5
    assert qdb("exec tradeId from trades").py() == [1, 2, 3, 4]


def test_missing_replay_stream_reports_not_found(tmp_path):
    from ingestion.import_trades import iter_log_batches

    with pytest.raises(FileNotFoundError):
        list(
            iter_log_batches(
                tmp_path / "missing.jsonl",
                10,
                RejectionLog(tmp_path / "rejected.jsonl"),
            )
        )


def test_replay_incomplete_tail_is_not_silently_accepted(tmp_path, trade):
    from ingestion.import_trades import iter_batches

    source = tmp_path / "input.jsonl"
    source.write_text(json.dumps(trade))
    with pytest.raises(ValueError, match="Incomplete"):
        list(iter_batches(source, 10, RejectionLog(tmp_path / "rejected.jsonl")))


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
            assert (
                kwargs["connection_timeout"]
                == settings.ingestion.connect_timeout_seconds
            )
            assert kwargs["reconnection_attempts"] == -1

        def __enter__(self):
            return qtp

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(replay.kx, "SyncQConnection", Connection)
    monkeypatch.setattr(replay, "INPUT_PATH", base)
    monkeypatch.setattr(
        replay, "RejectionLog", lambda: RejectionLog(tmp_path / "rejected.jsonl")
    )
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

from concurrent.futures import ThreadPoolExecutor

import pytest

import ingestion.log_rotation as rotation
from ingestion.health import IngestionHealth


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

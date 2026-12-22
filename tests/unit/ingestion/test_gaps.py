import json

import pytest

from ingestion.exchange_gaps import ExchangeGapTracker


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

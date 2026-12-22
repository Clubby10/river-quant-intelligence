import json
import threading

import pytest

import ingestion.log_rotation as rotation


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
    assert [
        json.loads(line)["id"]
        for path in files
        for line in path.read_text().splitlines()
    ] == list(range(7))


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


def test_active_partial_line_waits_until_completed(tmp_path):
    base = tmp_path / "trades.jsonl"
    base.write_bytes(b'{"id":')

    class CompleteOnWait(threading.Event):
        def wait(self, timeout=None):
            with base.open("ab") as output:
                output.write(b" 1}\n")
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

    assert (
        list(rotation.follow_log_lines(tmp_path / "missing.jsonl", StopOnWait())) == []
    )

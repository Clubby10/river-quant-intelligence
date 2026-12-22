import threading

import pytest

from ingestion import replay_cursor
from ingestion.health import IngestionHealth

pytestmark = pytest.mark.pykx


def test_resume_across_segments_and_replay_on_mismatch(tmp_path, monkeypatch):
    monkeypatch.setattr(replay_cursor, "BATCH_SIZE", 2)
    base = tmp_path / "trades.jsonl"
    base.write_bytes(b"a\n")
    segment = tmp_path / "trades.00000001.jsonl"
    segment.write_bytes(b"b\nc\nd\n")
    covered = True

    class Reply:
        def __init__(self, value):
            self.value = value

        def py(self):
            return self.value

    def connection(query, *args):
        return Reply(
            ["trades.log", 2, 123] if query == replay_cursor.JOURNAL else covered
        )

    def lines():
        return replay_cursor.pending_lines(
            connection, base, threading.Event(), 0.01, IngestionHealth()
        )

    stream = lines()
    assert [next(stream)[3] for _ in range(3)] == [b"a\n", b"b\n", b"c\n"]
    stream.close()  # Simulate loss of the third acknowledgement.
    assert next(lines())[3] == b"c\n"
    covered = False
    assert next(lines())[3] == b"a\n"
    covered = True
    base.write_bytes(b"x\n")
    assert next(lines())[3] == b"x\n"

"""Exercise real q journals in an isolated directory without opening any ports."""

import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from ingestion import replay_cursor
from ingestion.health import IngestionHealth


@pytest.fixture
def run_q(tmp_path, isolated_config):
    exe = shutil.which("q")
    if not exe:
        pytest.skip("q executable required")
    root = Path(__file__).resolve().parents[1]
    shutil.copytree(root / "q", tmp_path / "q")
    (tmp_path / "scripts").mkdir()
    shutil.copy(root / "scripts/recovery_stamp.py", tmp_path / "scripts")
    for name in ("tp", "hdb", "quote_hdb", "late", "quote_late"):
        (tmp_path / "data" / name).mkdir(parents=True)
    # Load production recovery functions without the live IPC subscription.
    source = (root / "q/rdb.q").read_text().split("@[.rdb.start;", 1)[0]

    def run(commands):
        (tmp_path / "check.q").write_text(source + "\n" + commands + '\n-1 "OK";\nexit 0;\n')
        result = subprocess.run([exe, "check.q", "-q"], cwd=tmp_path, timeout=15,
                                capture_output=True, text=True)
        assert result.returncode == 0 and "OK" in result.stdout, result.stdout + result.stderr
        return result.stdout

    return run


SETUP = r"""
\l q/journal.q
d:.z.d-2;
t:`timestamp$d;
r:(t;t;`BTC;1f;2f;42j);
s:(t;t;`BTC;1f;2f;43j);
qrow:(t;t;`$"BTC/USD";1f;2f;3f;4f;first 1?0Ng;0b);
"""
REPLAY = """
.recovery.start[];
show .recovery.replay[`:data/tp/closed;2j;1b];
show .recovery.replay[`:data/tp/active;1j;0b];
if[not (enlist 43j)~trades`tradeId;exit 2];
if[count quotes;exit 3];
"""


@pytest.mark.q
def test_archive_coverage_and_cache_invalidation(run_q, tmp_path):
    run_q(SETUP + """
.late.publish[d;enlist (cols trades)!r];
.quoteArchive.stageDay[d;enlist (cols quotes)!qrow];
.quoteArchive.publishDay[d];
`:data/tp/closed set ();
h:hopen `:data/tp/closed;
.rqi.appendTrade[h;r];
.rqi.appendQuote[h;qrow];
hclose h;
`:data/tp/active set ();
h:hopen `:data/tp/active;
.rqi.appendTrade[h;s];
hclose h;
""")
    assert "Built mapped" in run_q(REPLAY)
    assert "Skipped verified" in run_q(REPLAY)
    run_q(SETUP + ".late.publish[d;enlist (cols trades)!(t;t;`ETH;1f;2f;42j)];")
    assert "Skipped verified" in run_q(REPLAY + """
if[not .rqi.contains[.rqi.tradeIndex;`ETH;42j];exit 4];
if[.rqi.contains[.rqi.tradeIndex;`SOL;42j];exit 5];
""")
    (tmp_path / "data/recovery/checkpoint").write_bytes(b"damaged")
    assert "Built mapped" in run_q(REPLAY)
    for batch in (tmp_path / "data/late").glob("batch.*"):
        batch.unlink()
    result = run_q("""
.recovery.start[];
if[2<>.recovery.replay[`:data/tp/closed;2j;1b];exit 6];
if[not (enlist 42j)~trades`tradeId;exit 7];
if[count .recovery.state`covered;exit 8];
""")
    assert "Skipped verified" not in result


@pytest.mark.q
def test_empty_archive_and_uncovered_duplicates(run_q):
    run_q(SETUP + """
`:data/tp/closed set ();
h:hopen `:data/tp/closed;
do[2;.rqi.appendTrade[h;r]];
hclose h;
.recovery.start[];
if[2<>.recovery.replay[`:data/tp/closed;2j;1b];exit 2];
if[1<>count trades;exit 3];
if[count .recovery.state`covered;exit 4];
""")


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
        return Reply(["trades.log", 2, 123] if query == replay_cursor.JOURNAL else covered)

    def lines():
        return replay_cursor.pending_lines(connection, base, threading.Event(), 0.01, IngestionHealth())

    stream = lines()
    assert [next(stream)[3] for _ in range(3)] == [b"a\n", b"b\n", b"c\n"]
    stream.close()  # Simulate loss of the third acknowledgement.
    assert next(lines())[3] == b"c\n"
    covered = False
    assert next(lines())[3] == b"a\n"
    covered = True
    base.write_bytes(b"x\n")
    assert next(lines())[3] == b"x\n"


@pytest.mark.q
def test_retention_requires_both_archived_identities(run_q):
    run_q(SETUP + r"""
\l q/retention.q
.retention.coverage:update `g#tradeId from enlist `sym`tradeId!r 2 5;
.retention.quoteCoverage:update `g#quoteId from enlist `sym`quoteId!qrow 2 7;
.retention.covered:1b;
.retention.inspect[(`.rqi.insertTrade;r)];
.retention.inspect[(`.rqi.insertQuote;qrow)];
if[not .retention.covered;exit 2];
.retention.inspect[(`.rqi.insertTrade;s)];
if[.retention.covered;exit 3];
.retention.covered:1b;
.retention.quoteCoverage:0#.retention.quoteCoverage;
.retention.inspect[(`.rqi.insertQuote;qrow)];
if[.retention.covered;exit 4];
""")

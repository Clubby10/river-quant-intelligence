import pytest

from tests.helpers.q_process import ROOT


@pytest.fixture
def qdb(monkeypatch):
    import pykx as kx

    if not kx.licensed:
        pytest.skip("Embedded q license required for real-q integration tests")

    q_directory = ROOT / "q"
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

    pytest.importorskip("pykx")
    import ingestion.collect_trades as combined

    monkeypatch.setattr(
        combined, "run_quote_writer", lambda path, stop, health: stop.wait()
    )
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

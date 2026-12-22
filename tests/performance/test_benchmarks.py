"""Measurements use one operation per sample. No machine-specific speed gates."""

import json
import time
from datetime import datetime, timezone

import pytest
from websockets.sync.client import connect

from ingestion.exchange_messages import extract_trades
from ingestion.quote_messages import extract_quotes
from ingestion.rejections import RejectionLog
from ml.predict import MarketPredictor
from tests.helpers.fake_kraken import fake_exchange
from tests.helpers.market import observations
from tests.helpers.pipeline import TestStack

pytestmark = [pytest.mark.performance, pytest.mark.timeout(90)]


@pytest.mark.parametrize("channel", ["trade", "ticker"])
def test_decode_and_validate(benchmark, tmp_path, channel):
    stamp = "2025-04-03T00:00:00Z"
    row = dict(symbol="BTC/USD", timestamp=stamp)
    if channel == "trade":
        row.update(price=123, qty=1, trade_id=1, side="sell")
        decode = extract_trades
    else:
        row.update(bid=122, ask=124, bid_qty=1, ask_qty=2)
        decode = extract_quotes
    raw = json.dumps(dict(channel=channel, type="update", data=[row]))
    log = RejectionLog(tmp_path / "rejections.jsonl")
    result = benchmark.pedantic(
        decode, args=(raw, stamp, "BTC/USD", log), rounds=500, warmup_rounds=10
    )
    assert len(result) == 1 and log.count == 0


def test_single_row_inference(benchmark, fitted_model):
    model = MarketPredictor(fitted_model)
    rows = observations(1)
    result = benchmark.pedantic(
        model.predict, args=(rows,), rounds=100, warmup_rounds=3
    )
    assert result.predictedClass.iloc[0] in ("up", "down", "unchanged")


@pytest.fixture(scope="module")
def databases(tmp_path_factory):
    kx = pytest.importorskip("pykx")
    root = tmp_path_factory.mktemp("benchmark")
    stack = TestStack(root, root / "unused", "ws://127.0.0.1")
    with stack.running(dashboard=False):
        with (
            kx.SyncQConnection(
                host="127.0.0.1", port=stack.ports["tp"], timeout=10
            ) as tp,
            kx.SyncQConnection(
                host="127.0.0.1", port=stack.ports["rdb"], timeout=10
            ) as rdb,
            kx.SyncQConnection(
                host="127.0.0.1", port=stack.ports["hdb"], timeout=10
            ) as hdb,
        ):
            # Archive one completed day and retain today's events for the RDB query.
            tp(
                "{[d]{[t;i].tp.acceptTrade[(t;t;`BTC;100f;1f;i)]}[d;] each til 1000;::}[`timestamp$.z.d-3]"
            )
            tp("{[i].tp.acceptTrade[(.z.p;.z.p;`BTC;101f;1f;i)]} each 1000+til 1000;")
            deadline = time.monotonic() + 15
            while (
                not (stack.data / "hdb" / hdb("string .z.d-3").py().decode()).is_dir()
                or rdb("count trades").py() != 1000
            ):
                if time.monotonic() > deadline:
                    pytest.fail(stack.diagnostics())
                time.sleep(0.1)
            rdb('system "l q/features.q"')
            rdb(
                "sampleQuotes:([]bid:1000#99f;ask:1000#101f;bidSize:1000#1f;askSize:1000#2f)"
            )
            yield tp, rdb, hdb


@pytest.mark.parametrize(
    "service,query,expected",
    [
        ("rdb", "exec avg price from trades where sym=`BTC", 101.0),
        ("hdb", "count .hdb.tradesForDay[.z.d-3]", 1000),
        ("features", "count .features.quoteMetrics[sampleQuotes]", 1000),
        ("tp", ".tp.acceptTrade[(.z.p;.z.p;`BTC;101f;1f;10000+.tp.logCount)]", True),
    ],
    ids=["rdb-mean", "hdb-day", "quote-metrics", "tp-insert"],
)
def test_q_ipc(benchmark, databases, service, query, expected):
    tp, rdb, hdb = databases
    handle = {"rdb": rdb, "features": rdb, "hdb": hdb, "tp": tp}[service]
    result = benchmark.pedantic(handle, args=(query,), rounds=100, warmup_rounds=3)
    assert result.py() == expected
    if service == "features":
        benchmark.extra_info["rows"] = 1000


def test_market_http_and_stream(benchmark, tmp_path, fitted_model):
    with fake_exchange() as exchange:
        stack = TestStack(tmp_path, fitted_model, exchange)
        with stack.running():
            with connect(
                stack.url.replace("http:", "ws:") + "/ws/market", open_timeout=5
            ) as ws:
                ages = []
                while len(ages) < 5:
                    msg = json.loads(ws.recv(timeout=5))
                    if msg["type"] == "market_price":
                        event = datetime.fromisoformat(msg["data"]["timestamp"])
                        ages.append(
                            (datetime.now(timezone.utc) - event).total_seconds() * 1000
                        )
                # Includes snapshot scheduling and network transit on loopback.
                benchmark.extra_info["event_to_client_ms"] = ages
            response = benchmark.pedantic(
                stack.request, args=("/market/price",), rounds=100, warmup_rounds=3
            )
            assert response["symbol"] == "BTC/USD"


def test_journal_replay(benchmark, databases):
    """Replay a separate fixture file inside the disposable RDB, restoring its live table."""
    _, rdb, _ = databases
    rdb('system "l q/journal.q"')
    rdb('.bench.path:.cfg.path["bench.log"]; .bench.path set ();')
    rdb(
        "{[h]{[h;i].rqi.appendTrade[h;(.z.p;.z.p;`BTC;100f;1f;i)]}[h;] each 20000+til 1000; hclose h}[hopen .bench.path]"
    )
    benchmark.extra_info["rows"] = 1000
    benchmark.extra_info["journal_bytes"] = rdb("hcount .bench.path").py()
    replay = "{[]saved:trades; trades::update `g#tradeId from 0#trades; .recovery.replay[.bench.path;1000j;0b]; n:count trades; trades::saved; n}[]"
    result = benchmark.pedantic(rdb, args=(replay,), rounds=100, warmup_rounds=2)
    assert result.py() == 1000

import pytest

from tests.helpers.q_process import run_q

pytestmark = pytest.mark.q


def test_read_day_keeps_next_day_receive_times(tmp_path):
    run_q(
        tmp_path,
        r"""
\l q/historical.q

.hdb.tradesForDay:{[day]
    ([]
        sym:`BTC`ETH`BTC;
        eventTime:
            2026.11.30D23:59:59
            2026.11.30D12:00:00
            2026.11.30D12:00:00;
        receiveTime:
            2026.12.01D00:00:01
            2026.11.30D12:00:01
            2026.11.30D12:00:01
        )
    };

.hdb.quotesForDay:.hdb.tradesForDay;

mock:{[request].[first request;1_request]};

packet:.historical.readDay[mock;`BTC;2026.11.30];

tradeRows:packet`trades;
quoteRows:packet`quotes;

assert[2026.11.30=packet`eventDate];
assert[`BTC=packet`symbol];

assert[2=count tradeRows];
assert[2=count quoteRows];
assert[all `BTC=tradeRows`sym];
assert[all `BTC=quoteRows`sym];

assert[2026.11.30D12:00:01=first tradeRows`receiveTime];
assert[2026.12.01D00:00:01=last tradeRows`receiveTime];
assert[2026.12.01D00:00:01=last quoteRows`receiveTime];
""",
    )


WINDOW_FIXTURE = r"""
\l q/historical.q

.historical.catalog:{[connection]
    ([]
        eventDate:2026.11.29 2026.11.30 2026.12.01;
        tradesPublished:111b;
        quotesPublished:011b
        )
    };

.hdb.tradesForDay:{[day]
    ([]
        sym:`BTC`ETH`BTC;
        eventTime:3#`timestamp$day;
        receiveTime:
            2026.12.01D00:00:01
            2026.12.01D00:00:01
            2026.12.01D00:00:02;
        tradeId:(3*`long$day)+til 3
        )
    };

.hdb.quotesForDay:{[day]
    ([]
        sym:`BTC`ETH`BTC;
        eventTime:3#`timestamp$day;
        receiveTime:
            2026.12.01D00:00:01
            2026.12.01D00:00:01
            2026.12.01D00:00:02;
        quoteId:3?0Ng
        )
    };

mock:{[request].[first request;1_request]};
"""


def test_window_searches_each_feed_and_respects_boundaries(tmp_path):
    run_q(
        tmp_path,
        WINDOW_FIXTURE
        + r"""
packet:.historical.readWindow[
    mock;
    `BTC;
    2026.12.01D00:00:01;
    2026.12.01D00:00:02];

tradeRows:packet`trades;
quoteRows:packet`quotes;

assert[3=count tradeRows];
assert[2=count quoteRows];

assert[all `BTC=tradeRows`sym];
assert[all `BTC=quoteRows`sym];

assert[all 2026.12.01D00:00:01=tradeRows`receiveTime];
assert[all 2026.12.01D00:00:01=quoteRows`receiveTime];

assert[2026.11.29 in `date$tradeRows`eventTime];
""",
    )


def test_conflicting_returned_trade_identity_is_rejected(tmp_path):
    run_q(
        tmp_path,
        r"""
\l q/historical.q

rows:([]
    sym:2#`BTC;
    tradeId:2#1j;
    receiveTime:2#2026.12.01D00:00:01;
    price:100 101f
    );

.historical.mergeRows[rows;`sym`tradeId];
""",
        error="Conflicting archived identities",
    )

import shutil

import pytest

from test_features import run_q


pytestmark = pytest.mark.skipif(
    shutil.which("q") is None,
    reason="q executable is required",
)


def test_read_day_keeps_next_day_receive_times(tmp_path):
    run_q(tmp_path, r'''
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
''')
import pytest

from tests.helpers.q_process import run_q

pytestmark = pytest.mark.q


FEATURE_FIXTURE = r"""
\l q/historical.q

n:181;
times:2026.11.30D12:00:00+0D00:00:01*til n;

quotes:([]
    sym:n#`BTC;
    receiveTime:times;
    eventTime:times;
    bid:n#99f;
    ask:n#101f;
    bidSize:n#1f;
    askSize:n#1f
    );

trades:([]
    sym:3#`BTC;
    receiveTime:
        2026.11.30D12:00:30
        2026.11.30D12:01:30
        2026.11.30D12:02:01;
    price:100 100 999f;
    size:50 2 999f
    );

.test.catalog:([]
    eventDate:enlist 2026.11.30;
    tradesPublished:enlist 1b;
    quotesPublished:enlist 1b
    );

.historical.readWindow:{
    [connection;symbol;windowStart;windowEnd]

    .test.readStart::windowStart;

    `quotes`trades`catalog!(quotes;trades;.test.catalog)
    };

.coverage.read:{[path;symbol;snapshotTime]
    ([]
        startTime:enlist 2026.11.30D12:00:00;
        endTime:enlist 2026.11.30D12:05:00
        )
    };

calls:0;
mock:{[request]calls+:1;.[first request;1_request]};

start:2026.11.30D12:02:00;
stop:2026.11.30D12:02:02;
"""


@pytest.mark.parametrize("covered", [True, False])
def test_historical_features_match_rdb_and_keep_readiness(
    tmp_path,
    covered,
):
    coverage = "" if covered else ".coverage.read:{[p;s;t].coverage.empty};\n"

    checks = (
        r"""
assert[all actual`featuresReady];
assert[all 2f=actual`volume60s];
assert[all 100f=actual`vwap60s];
"""
        if covered
        else r"""
assert[not any actual`featuresReady];
assert[all null actual`volume60s];
"""
    )

    run_q(
        tmp_path,
        FEATURE_FIXTURE
        + coverage
        + r"""
expected:.features.rdbMarketFeatures[
    mock;`BTC;start;stop;0D00:00:05];

assert[1=calls];

packet:.historical.featurePacket[
    mock;`BTC;start;stop;0D00:00:05];

actual:packet`features;

assert[expected~actual];
assert[2=count actual];
assert[start=first actual`predictionTime];
assert[2026.11.30D12:00:55=.test.readStart];
"""
        + checks
        + r"""
quotes:update bid:999f,ask:1001f from quotes
    where receiveTime>=stop;

trades:update price:10000f,size:10000f from trades
    where receiveTime>=stop-0D00:00:01;

again:.historical.featurePacket[
    mock;`BTC;start;stop;0D00:00:05];

assert[actual~again`features];
""",
    )


def test_missing_archive_feed_is_rejected(tmp_path):
    run_q(
        tmp_path,
        FEATURE_FIXTURE
        + r"""
.test.catalog:update quotesPublished:0b from .test.catalog;

.historical.featurePacket[
    mock;`BTC;start;stop;0D00:00:05];
""",
        error="Expanded window includes a date without both published feeds",
    )

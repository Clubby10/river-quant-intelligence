import json

import pandas as pd
import pytest

from ml.market_features import read_quotes
from ml.side_volume import read_trades


def test_quote_reader_bounds_and_incomplete_active_record(tmp_path):
    start = pd.Timestamp("2025-01-01T00:00:00Z")
    times = pd.date_range(start - pd.Timedelta(seconds=1), periods=6, freq="s")
    for index, segment in enumerate([times[:3], times[3:]]):
        path = tmp_path / f"btc_usd_quotes.{index + 1:08d}.jsonl"
        with path.open("w") as stream:
            for t in segment:
                row = {
                    "received_timestamp": t.isoformat(),
                    "bid": 99,
                    "ask": 101,
                    "bid_quantity": 1,
                    "ask_quantity": 2,
                }
                print(json.dumps(row), file=stream)
            if index:
                stream.write('{"bid":')
    result = read_quotes(start, times[4], tmp_path)
    assert result.received.to_list() == list(times[1:5])
    assert result.askSize.to_list() == [2.0] * 4


def test_trade_reader_deduplicates_across_rotations_and_orders_by_receipt(
    tmp_path, trade
):
    for i, identity in enumerate([1, 2, 2, 3]):
        path = tmp_path / f"btc_usd_trades.{i + 1:08d}.jsonl"
        row = trade | {
            "trade_id": identity,
            "received_timestamp": f"2026-12-01T00:00:0{4 - identity}Z",
            "price": identity,
        }
        path.write_text(json.dumps(row) + "\n")
    assert read_trades(tmp_path).price.to_list() == [3.0, 2.0, 1.0]
    assert read_trades(tmp_path, recent=True).price.to_list() == [3.0, 2.0]
    path.write_text(json.dumps(row | {"symbol": "ETH/USD"}) + "\n")
    with pytest.raises(ValueError, match="symbol"):
        read_trades(tmp_path)


def test_missing_captures_fail_closed(tmp_path):
    with pytest.raises(ValueError, match="Missing raw"):
        read_trades(tmp_path)
    now = pd.Timestamp("2025-01-01T00:00:00Z")
    with pytest.raises(ValueError, match="Missing raw"):
        read_quotes(now, now, tmp_path)

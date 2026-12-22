import numpy as np
import pandas as pd
import pytest

from ml import market_features as market


def test_market_windows_and_no_future_data(monkeypatch):
    t = pd.Timestamp("2026-12-08T12:00:00Z")
    quotes = pd.DataFrame(
        {
            "received": pd.date_range(
                end=t + pd.Timedelta(seconds=1), periods=32, freq="s"
            ),
            "bid": np.arange(69.0, 101.0),
            "ask": np.arange(71.0, 103.0),
            "bidSize": [1.0] * 30 + [3.0, 99.0],
            "askSize": 1.0,
        }
    )
    monkeypatch.setattr(market, "read_quotes", lambda start, end: quotes)
    trades = pd.DataFrame(
        {
            "received": t - pd.to_timedelta([60, 10, 0], unit="s"),
            "side": ["sell", "buy", "sell"],
            "size": [1.0, 3.0, 99.0],
            "price": [96.0, 100.0, 1.0],
        }
    )
    rows = pd.DataFrame(
        {
            "sym": ["BTC/USD"],
            "predictionTime": [t],
            "volume60s": [4.0],
            "spreadBps": [200.0],
            "bookImbalance": [0.5],
        }
    )
    row = market.add_market_features(rows, trades, pd.Timedelta(seconds=5)).iloc[0]
    assert row.tradeImbalance60s == 0.5
    assert row.tradeImbalance10s == 1
    assert row.micropriceBps == 50
    assert row.vwapDeviation60sBps == pytest.approx(10000 / 99)
    for n in market.WINDOWS:
        assert row[f"momentum{n}sBps"] == pytest.approx(10000 * n / (100 - n))
        assert row[f"volatility{n}sBps"] == pytest.approx(
            np.std(10000 / np.arange(100 - n, 100))
        )
        assert row[f"bookImbalanceChange{n}s"] == 0.5


def test_changing_future_quotes_and_trades_cannot_change_earlier_features(monkeypatch):
    now = pd.Timestamp("2025-05-01T12:00:00Z")
    times = pd.date_range(end=now + pd.Timedelta(seconds=1), periods=62, freq="s")
    quotes = pd.DataFrame(
        {"received": times, "bid": 99.0, "ask": 101.0, "bidSize": 2.0, "askSize": 2.0}
    )
    trades = pd.DataFrame(
        {"received": times, "side": "buy", "price": 100.0, "size": 1.0}
    )
    rows = pd.DataFrame(
        {
            "sym": ["BTC/USD"],
            "predictionTime": [now],
            "volume60s": [60.0],
            "spreadBps": [200.0],
            "bookImbalance": [0.0],
        }
    )
    monkeypatch.setattr(market, "read_quotes", lambda start, end: quotes)
    age = pd.Timedelta(seconds=5)
    before = market.add_market_features(rows, trades, age)
    quotes.loc[times > now, ["bid", "ask", "bidSize"]] = [499.0, 501.0, 10.0]
    trades.loc[times >= now, ["price", "size"]] = [500.0, 400.0]
    pd.testing.assert_frame_equal(before, market.add_market_features(rows, trades, age))

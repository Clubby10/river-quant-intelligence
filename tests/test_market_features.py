import numpy as np
import pandas as pd
import pytest

from ml import market_features as market


def test_market_windows_and_no_future_data(monkeypatch):
    t = pd.Timestamp("2026-12-08T12:00:00Z")
    quotes = pd.DataFrame({
        "received": pd.date_range(end=t + pd.Timedelta(seconds=1), periods=32, freq="s"),
        "bid": np.arange(69., 101.), "ask": np.arange(71., 103.),
        "bidSize": [1.] * 30 + [3., 99.], "askSize": 1.,
    })
    monkeypatch.setattr(market, "read_quotes", lambda start, end: quotes)
    trades = pd.DataFrame({
        "received": t - pd.to_timedelta([60, 10, 0], unit="s"),
        "side": ["sell", "buy", "sell"], "size": [1., 3., 99.], "price": [96., 100., 1.],
    })
    rows = pd.DataFrame({"sym": ["BTC/USD"], "predictionTime": [t], "volume60s": [4.],
                         "spreadBps": [200.], "bookImbalance": [.5]})
    row = market.add_market_features(rows, trades, pd.Timedelta(seconds=5)).iloc[0]
    assert row.tradeImbalance60s == .5
    assert row.tradeImbalance10s == 1
    assert row.micropriceBps == 50
    assert row.vwapDeviation60sBps == pytest.approx(10000 / 99)
    for n in market.WINDOWS:
        assert row[f"momentum{n}sBps"] == pytest.approx(10000 * n / (100 - n))
        assert row[f"volatility{n}sBps"] == pytest.approx(np.std(10000 / np.arange(100-n, 100)))
        assert row[f"bookImbalanceChange{n}s"] == .5

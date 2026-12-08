"""Add BTC volume by aggressor side using local Kraken receive timestamps."""

import json
from pathlib import Path

import numpy as np
import pandas as pd

SIDE_COLUMNS = ("buyVolume10s", "sellVolume10s", "buyVolume60s", "sellVolume60s")
RAW = Path(__file__).resolve().parents[1] / "data" / "raw"


def read_trades(directory=RAW, *, recent=False):
    paths = sorted(directory.glob("btc_usd_trades.*.jsonl"))
    if not paths:
        raise ValueError("Missing raw BTC/USD trades")
    records = {}
    for path in (paths[-2:] if recent else paths):
        with path.open("rb") as stream:
            if recent:
                stream.seek(max(0, path.stat().st_size - 2_000_000))
                if stream.tell():
                    stream.readline()
            for line in stream:
                if not line.endswith(b"\n"):
                    continue
                trade = json.loads(line)
                if trade["symbol"] != "BTC/USD" or trade["side"] not in ("buy", "sell"):
                    raise ValueError("Unexpected trade symbol or side")
                records.setdefault(trade["trade_id"], (
                    trade["received_timestamp"], trade["side"], float(trade["quantity"]), float(trade["price"])
                ))
    trades = pd.DataFrame(records.values(), columns=["received", "side", "size", "price"])
    trades["received"] = pd.to_datetime(trades.received, utc=True, format="ISO8601")
    return trades.sort_values("received")


def add_side_volumes(rows, trades):
    """Sum trades received in [prediction time - window, prediction time)."""
    if not rows["sym"].eq("BTC/USD").all():
        raise ValueError("Side volumes require BTC/USD")
    result = rows.copy()
    times = pd.to_datetime(rows.predictionTime, utc=True)
    received = trades.received
    end = received.searchsorted(times)
    for side in ("buy", "sell"):
        sizes = trades["size"].where(trades.side == side, 0.0)
        cumulative = np.r_[0.0, sizes.to_numpy().cumsum()]
        for seconds in (10, 60):
            start = received.searchsorted(times - pd.Timedelta(seconds=seconds))
            result[f"{side}Volume{seconds}s"] = cumulative[end] - cumulative[start]
    total = result.buyVolume60s + result.sellVolume60s
    if not np.allclose(total, rows.volume60s, rtol=1e-8, atol=1e-8):
        raise ValueError("Raw trade volume disagrees with q volume60s")
    return result

"""Reconstruct short windows from receive-time Kraken captures."""

import json
from datetime import datetime

import numpy as np
import pandas as pd

from .side_volume import RAW, SIDE_COLUMNS, add_side_volumes

WINDOWS = (5, 10, 30)
MARKET_COLUMNS = (
    "tradeImbalance10s", "tradeImbalance60s", "micropriceBps",
    "vwapDeviation60sBps",
    *(f"momentum{n}sBps" for n in WINDOWS),
    *(f"volatility{n}sBps" for n in WINDOWS),
    *(f"bookImbalanceChange{n}s" for n in WINDOWS),
)
EXTENDED_COLUMNS = SIDE_COLUMNS + MARKET_COLUMNS


def read_quotes(start, end, directory=RAW):
    """Read newest files first, stopping after the requested warm-up."""
    records = []
    for path in sorted(directory.glob("btc_usd_quotes.*.jsonl"), reverse=True):
        with path.open("rb") as stream:
            first = stream.readline()
            if not first.endswith(b"\n"):
                continue
            if datetime.fromisoformat(json.loads(first)["received_timestamp"]) > end:
                continue
            # Seek backwards in blocks for live predictions on large files.
            stream.seek(0, 2)
            position = stream.tell()
            suffix = b""
            tail = True
            while position:
                length = min(position, 512 * 1024)
                position -= length
                stream.seek(position)
                lines = (stream.read(length) + suffix).split(b"\n")
                if tail:
                    lines.pop()  # Ignore an unfinished final record.
                    tail = False
                suffix = lines.pop(0) if position else b""
                for line in reversed(lines):
                    if not line:
                        continue
                    quote = json.loads(line)
                    timestamp = datetime.fromisoformat(quote["received_timestamp"])
                    if timestamp < start:
                        break
                    if timestamp <= end:
                        records.append((timestamp, float(quote["bid"]), float(quote["ask"]),
                                        float(quote["bid_quantity"]), float(quote["ask_quantity"])))
                else:
                    continue
                break
            else:
                continue
            break
    if not records:
        raise ValueError("Missing raw BTC/USD quotes")
    return pd.DataFrame(records[::-1], columns=["received", "bid", "ask", "bidSize", "askSize"])


def add_market_features(rows, trades, max_age):
    result = add_side_volumes(rows, trades)
    times = pd.to_datetime(rows.predictionTime, utc=True)
    quotes = read_quotes(times.min() - pd.Timedelta(seconds=30) - max_age, times.max())
    received = quotes.received
    mid = ((quotes.bid + quotes.ask) / 2).to_numpy()
    imbalance = ((quotes.bidSize - quotes.askSize) / (quotes.bidSize + quotes.askSize)).to_numpy()
    history = []
    for lag in range(31):
        sample = times - pd.Timedelta(seconds=lag)
        index = received.searchsorted(sample, side="right") - 1
        if (index < 0).any() or (sample.array - received.array[index] > max_age).any():
            raise ValueError("Missing or stale quote history")
        history.append(mid[index])
        if lag == 0:
            if not np.allclose(imbalance[index], rows.bookImbalance):
                raise ValueError("Raw book imbalance disagrees with q")
        elif lag in WINDOWS:
            result[f"bookImbalanceChange{lag}s"] = rows.bookImbalance - imbalance[index]

    # Weighted best bid/ask minus midpoint, expressed in basis points.
    result["micropriceBps"] = rows.spreadBps * rows.bookImbalance / 2
    prices = np.stack(history)
    returns = 10000 * (prices[:-1] / prices[1:] - 1)
    for n in WINDOWS:
        result[f"momentum{n}sBps"] = 10000 * (prices[0] / prices[n] - 1)
        result[f"volatility{n}sBps"] = returns[:n].std(axis=0)

    for n in (10, 60):
        buy = result[f"buyVolume{n}s"]
        sell = result[f"sellVolume{n}s"]
        result[f"tradeImbalance{n}s"] = (buy - sell).div((buy + sell).replace(0, np.nan)).fillna(0)

    start = trades.received.searchsorted(times - pd.Timedelta(seconds=60))
    end = trades.received.searchsorted(times)
    notional = np.r_[0., (trades.price * trades["size"]).to_numpy().cumsum()]
    traded = notional[end] - notional[start]
    ratio = np.divide(prices[0] * rows.volume60s.to_numpy(), traded,
                      out=np.ones(len(rows)), where=traded > 0)
    result["vwapDeviation60sBps"] = 10000 * (ratio - 1)
    return result

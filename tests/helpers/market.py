"""Small reproducible inputs shared by offline and end-to-end tests."""

from datetime import timedelta

import numpy as np
import pandas as pd


def observations(n=180, start="2025-03-01T00:00:00Z"):
    from ml.dataset import FEATURE_COLUMNS

    times = pd.date_range(start, periods=n, freq="s")
    rng = np.random.default_rng(124)
    rows = pd.DataFrame(
        rng.normal(size=(n, len(FEATURE_COLUMNS))), columns=FEATURE_COLUMNS
    )
    return rows.assign(
        sym="BTC/USD",
        predictionTime=times,
        labelEnd=times + timedelta(seconds=5),
        label=np.resize(["down", "unchanged", "up"], n),
        featuresReady=True,
    )


def model_metadata():
    return {
        "symbol": "BTC/USD",
        "horizon": timedelta(seconds=5),
        "maxQuoteAge": timedelta(seconds=5),
    }

import pandas as pd
import pytest

from ml.side_volume import SIDE_COLUMNS, add_side_volumes


def test_side_windows_include_start_exclude_target_and_check_total():
    target = pd.Timestamp("2026-12-08T12:00:00Z")
    trades = pd.DataFrame(
        {
            "received": target - pd.to_timedelta([61, 60, 11, 10, 1, 0], unit="s"),
            "side": ["buy", "sell", "buy", "buy", "sell", "buy"],
            "size": [100, 1, 2, 3, 4, 100],
        }
    )
    rows = pd.DataFrame(
        {"sym": ["BTC/USD"], "predictionTime": [target], "volume60s": [10.0]}
    )
    enriched = add_side_volumes(rows, trades)
    assert enriched.loc[0, list(SIDE_COLUMNS)].tolist() == [3, 4, 5, 5]
    with pytest.raises(ValueError, match="disagrees"):
        add_side_volumes(rows.assign(volume60s=11), trades)

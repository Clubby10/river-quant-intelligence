import pandas as pd
import pytest

from ml.walk_forward import build_folds


def sample_rows():
    times = pd.date_range(
        "2026-12-05T01:00:00Z",
        periods=180,
        freq="s",
    )
    return pd.DataFrame({
        "predictionTime": times,
        "labelEnd": times + pd.Timedelta(seconds=10),
    })


def test_fold_boundaries_exclude_overlapping_labels():
    first = pd.Timestamp("2026-12-05T01:01:00Z")
    folds = build_folds(
        sample_rows(),
        first,
        pd.Timedelta(minutes=1),
        2,
        pd.Timestamp("2026-12-05T01:03:00Z"),
    )

    assert [len(fold[3]) for fold in folds] == [50, 110]
    assert [len(fold[4]) for fold in folds] == [50, 50]

    for _, start, end, train, validation in folds:
        assert (train["labelEnd"] < start).all()
        assert (validation["predictionTime"] >= start).all()
        assert (validation["labelEnd"] < end).all()


def test_folds_cannot_enter_outer_validation():
    with pytest.raises(ValueError, match="original training period"):
        build_folds(
            sample_rows(),
            pd.Timestamp("2026-12-05T01:01:00Z"),
            pd.Timedelta(minutes=1),
            3,
            pd.Timestamp("2026-12-05T01:03:00Z"),
        )
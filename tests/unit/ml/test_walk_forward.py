import json

import pandas as pd
import pytest

from ml.dataset import FEATURE_COLUMNS
from ml.walk_forward import build_folds, compare_models


def sample_rows():
    times = pd.date_range(
        "2026-12-05T01:00:00Z",
        periods=180,
        freq="s",
    )
    return pd.DataFrame(
        {
            "predictionTime": times,
            "labelEnd": times + pd.Timedelta(seconds=10),
        }
    )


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


def test_compare_models_returns_report_for_all_five_models():
    rows = sample_rows()
    for column in FEATURE_COLUMNS:
        rows[column] = range(len(rows))
    labels = ("down", "unchanged", "up")
    rows["label"] = [labels[i % len(labels)] for i in range(len(rows))]

    start = pd.Timestamp("2026-12-05T01:01:00Z")
    window = pd.Timedelta(minutes=1)
    folds = build_folds(rows, start, window, 1, start + window)
    records, settings = compare_models(folds)

    expected_models = {
        "dummy",
        "logistic",
        "balanced_logistic",
        "random_forest",
        "gradient_boosting",
    }
    assert len(records) == len(expected_models)
    assert {record["model"] for record in records} == expected_models
    assert set(settings) == expected_models

    validation_rows = len(folds[0][4])
    for record in records:
        assert record["validation_rows"] == validation_rows
        assert (
            record["pred_down"] + record["pred_unchanged"] + record["pred_up"]
            == validation_rows
        )

    json.dumps({"model_settings": settings, "results": records}, allow_nan=False)


def test_baseline_scores_match_comparison_on_identical_folds():
    from ml.walk_forward import evaluate_folds
    from tests.helpers.market import observations

    rows = observations()
    start = rows.predictionTime.iloc[60]
    minute = pd.Timedelta(minutes=1)
    folds = build_folds(rows, start, minute, 1, start + minute)
    baseline, _ = evaluate_folds(folds)
    comparison, _ = compare_models(folds)
    assert [row["model"] for row in baseline] == ["dummy", "logistic"]
    assert baseline == [
        row for row in comparison if row["model"] in ("dummy", "logistic")
    ]

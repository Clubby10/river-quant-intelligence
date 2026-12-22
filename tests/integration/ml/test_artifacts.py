import joblib
import numpy as np
import pandas as pd
import pytest

from ml import artifacts
from ml.dataset import make_xy
from ml.predict import MarketPredictor
from tests.helpers.market import model_metadata, observations


def test_artifact_versions_and_prediction_roundtrip(fitted_model):
    artifact = artifacts.load_artifact(fitted_model)
    rows = observations(6)
    X, _ = make_xy(rows)
    model = artifact["model"]
    second = artifacts.save_artifact(
        model, artifact["dataset_path"], model_metadata(), {}, X
    )
    assert fitted_model.name == "logistic_regression_v1.joblib"
    assert second.name == "logistic_regression_v2.joblib"
    forecast = MarketPredictor(second).predict(rows.iloc[:, ::-1])
    np.testing.assert_array_equal(forecast.predictedClass, model.predict(X))
    np.testing.assert_allclose(
        forecast[["prob_down", "prob_unchanged", "prob_up"]], model.predict_proba(X)
    )
    pd.testing.assert_series_equal(
        forecast.horizonEnd, rows.labelEnd, check_names=False
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("format_version", 900),
        ("versions", {}),
        ("feature_columns", ["foreign"]),
        ("class_order", ["up", "down", "unchanged"]),
    ],
)
def test_incompatible_metadata(fitted_model, field, value):
    packet = joblib.load(fitted_model)
    joblib.dump(packet | {field: value}, fitted_model)
    with pytest.raises(ValueError):
        artifacts.load_artifact(fitted_model)


def test_predictor_rejects_ambiguous_or_stale_rows(fitted_model):
    predictor = MarketPredictor(fitted_model)
    rows = observations(3)
    for invalid in (
        rows.iloc[:0],
        rows.assign(sym="ETH/USD"),
        rows.assign(predictionTime="bad"),
        rows.assign(predictionTime=pd.NaT),
        pd.concat([rows, rows]),
        pd.concat([rows, rows[["sym"]]], axis=1),
        rows.drop(columns=["spreadBps"]),
        rows.assign(featuresReady=False),
        rows.assign(featuresReady=1),
        rows.assign(spreadBps="oops"),
        rows.assign(spreadBps=np.nan),
    ):
        with pytest.raises(ValueError):
            predictor.predict(invalid)

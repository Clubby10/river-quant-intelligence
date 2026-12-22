"""Use real prediction serialization and a private SQLite database."""

import json
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import Mock

import pandas as pd
import pytest

pytestmark = pytest.mark.pykx
pytest.importorskip("pykx")

from ml import live
from ml.predict import MarketPredictor
from tests.helpers.market import observations


@pytest.fixture
def database(tmp_path):
    with closing(live.open_prediction_log(tmp_path / "logs/live.db")) as db:
        yield db


def test_one_entry_per_model_symbol_and_time(database, fitted_model, monkeypatch):
    predictor = MarketPredictor(fitted_model)
    target = pd.Timestamp.now(tz="UTC") - pd.Timedelta(seconds=1)
    rows = observations(1, target).assign(quoteReceiveTime=target)
    monkeypatch.setattr(live, "read_features", lambda *args: rows)
    for key in ("first", "first", "second"):
        live.process_target(None, predictor, database, key, target)
    results = database.execute(
        "SELECT payload FROM predictions ORDER BY model_sha256"
    ).fetchall()
    assert len(results) == 2
    record = json.loads(results[0][0])
    assert record["modelSha256"] == "first"
    assert record["sym"] == "BTC/USD"
    assert pd.Timestamp(record["horizonEnd"]) == target + predictor.horizon
    assert record["decisionLagMs"] >= 1000


@pytest.mark.parametrize(
    "lag,age,ready",
    [(8, 1, True), (1, 10, True), (1, -30, True), (-10, 0, True), (1, 1, False)],
)
def test_ineligible_targets_never_reach_model(database, monkeypatch, lag, age, ready):
    now = pd.Timestamp.now(tz="UTC")
    target = now - pd.Timedelta(seconds=lag)
    rows = observations(1, target).assign(
        featuresReady=ready, quoteReceiveTime=now - pd.Timedelta(seconds=age)
    )
    monkeypatch.setattr(live, "read_features", lambda *args: rows)
    model = SimpleNamespace(max_quote_age=pd.Timedelta(seconds=5), predict=Mock())
    live.process_target(None, model, database, "key", target)
    model.predict.assert_not_called()
    assert database.execute("SELECT count(*) FROM predictions").fetchone() == (0,)


@pytest.mark.parametrize("count", [0, 1, 2])
def test_unexpected_feature_batch_is_rejected(database, monkeypatch, count):
    rows = observations(2).head(count)
    monkeypatch.setattr(live, "read_features", lambda *args: rows)
    with pytest.raises(RuntimeError, match="feature row|timestamp"):
        live.process_target(
            None, None, database, "key", pd.Timestamp("2025-05-01T00:00:00Z")
        )

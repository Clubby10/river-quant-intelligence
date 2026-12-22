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


def test_loop_only_scores_each_completed_horizon_once(database, monkeypatch):
    base = pd.Timestamp("2025-01-01T00:00:00Z")
    clock = Mock()
    clock.now.side_effect = [base + pd.Timedelta(seconds=s) for s in (1, 2, 5, 6)]
    monkeypatch.setattr(
        live, "pd", SimpleNamespace(Timestamp=clock, Timedelta=pd.Timedelta)
    )
    monkeypatch.setattr(
        live,
        "time",
        SimpleNamespace(sleep=Mock(side_effect=[None, None, None, KeyboardInterrupt])),
    )
    process = Mock()
    monkeypatch.setattr(live, "process_target", process)
    with pytest.raises(KeyboardInterrupt):
        live.run_live(None, SimpleNamespace(horizon="5s"), database, "key")
    assert [call.args[-1] for call in process.call_args_list] == [
        base,
        base + pd.Timedelta(seconds=5),
    ]


def test_live_cli_uses_requested_port_log_and_closes_handle(
    fitted_model, tmp_path, monkeypatch
):
    import hashlib
    import sys

    from config import settings

    log = tmp_path / "custom.db"
    monkeypatch.setattr(
        sys, "argv", ["live", str(fitted_model), "--port", "6222", "--log", str(log)]
    )
    q = Mock(side_effect=[None, 42, None])
    monkeypatch.setattr(live, "kx", SimpleNamespace(q=q, SymbolAtom=str))
    monkeypatch.chdir(tmp_path)
    run = Mock(side_effect=KeyboardInterrupt)
    monkeypatch.setattr(live, "run_live", run)
    live.main()
    assert log.exists()
    assert q.call_args_list[1].args[1] == f"{settings.network.host}:6222"
    assert (
        run.call_args.args[3] == hashlib.sha256(fitted_model.read_bytes()).hexdigest()
    )
    assert q.call_args.args == ("hclose", 42)

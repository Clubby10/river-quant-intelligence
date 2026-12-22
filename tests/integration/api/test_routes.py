import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, Mock

import pytest

from api import health, market, prediction


def insert(payload, when):
    with closing(sqlite3.connect(prediction.PREDICTION_LOG)) as db, db:
        db.execute(
            "CREATE TABLE predictions(model_sha256, sym, prediction_time, payload)"
        )
        db.execute(
            "INSERT INTO predictions VALUES (?,?,?,?)",
            ("fixture", "BTC/USD", when.isoformat(), json.dumps(payload)),
        )


@pytest.mark.parametrize(
    "path", ["/market/price", "/market/stats", "/market/history", "/prediction"]
)
def test_unavailable_dependency_returns_503(client, path):
    result = client.get(path)
    assert result.status_code == 503
    assert result.json()["detail"]


@pytest.mark.parametrize(
    "query_string", ["seconds=0", "seconds=3601", "seconds=1.2", "symbol=ETH/USD"]
)
def test_history_rejects_invalid_requests(client, query_string):
    assert client.get("/market/history?" + query_string).status_code == 422


@pytest.mark.parametrize("feed", [True, False])
def test_feed_health_independent_of_prediction_log(client, query, feed):
    query.return_value = Mock(py=lambda: feed)
    assert client.get("/health").json() == {
        "market_feed": "healthy" if feed else "unhealthy",
        "database": "healthy",
        "prediction_engine": "unknown",
        "backend_api": "healthy",
    }


def test_database_failure_is_distinct_from_stale_feed(client):
    statuses = client.get("/health").json()
    assert statuses["database"] == "unhealthy"
    assert statuses["market_feed"] == "unknown"


@pytest.mark.parametrize("delay,expected", [(1, 200), (60, 503), (-60, 503)])
def test_forecast_lifetime_and_health(client, delay, expected):
    when = datetime.now(UTC) - timedelta(seconds=delay)
    insert(
        {
            "sym": "BTC/USD",
            "predictedClass": "unchanged",
            "prob_up": 0.2,
            "prob_down": 0.3,
            "prob_unchanged": 0.5,
            "predictionTime": when.isoformat(),
            "horizonEnd": (when + timedelta(seconds=5)).isoformat(),
        },
        when,
    )
    response = client.get("/prediction")
    assert response.status_code == expected
    if expected == 200:
        assert response.json()["direction"] == "Neutral"
        assert response.json()["probabilities"] == {
            "up": 0.2,
            "neutral": 0.5,
            "down": 0.3,
        }
    assert health.check_prediction_engine() == (
        "healthy" if delay == 1 else "unhealthy"
    )


@pytest.mark.parametrize(
    "payload", [None, {}, {"predictedClass": "invalid", "sym": "BTC/USD"}]
)
def test_bad_stored_prediction(client, payload):
    insert(payload, datetime.now(UTC))
    response = client.get("/prediction")
    assert response.status_code == 500
    assert "invalid format" in response.json()["detail"]


def test_corrupt_sqlite_file_is_unavailable(client):
    prediction.PREDICTION_LOG.write_bytes(b"corrupt" * 100)
    assert client.get("/prediction").status_code == 503
    assert health.check_prediction_engine() == "unknown"


def test_price_uses_most_recent_reference_across_databases(client, query, monkeypatch):
    now = datetime.now(UTC).replace(tzinfo=None)
    query.return_value = Mock(py=lambda: {"price": [110.0], "eventTime": [now]})
    refs = AsyncMock(
        side_effect=[
            (now - timedelta(minutes=10, seconds=3), 1, 99.0),
            (now - timedelta(minutes=10), 2, 100.0),
        ]
    )
    monkeypatch.setattr(market, "read_refrence_trade", refs)
    result = client.get("/market/price").json()
    assert result["price"] == 110.0
    assert result["change_10m_pct"] == pytest.approx(10)
    assert refs.await_count == 2


@pytest.mark.parametrize("fresh", [False, True])
def test_quote_freshness_and_unavailable_warmup_metrics(client, query, fresh):
    market.kx.q.return_value.py.return_value = {
        "quoteFresh": [fresh],
        "spreadBps": [2.0],
        "priceHistoryReady": [False],
        "momentum60sBps": [float("nan")],
        "volatility60sBps": [float("nan")],
    }
    response = client.get("/market/stats")
    assert response.status_code == (200 if fresh else 503)
    if fresh:
        assert response.json()["momentum_60s_bps"] is None
        assert response.json()["spread_bps"] == 2.0


@pytest.mark.parametrize("hour,expected", [(0, 2), (12, 1)])
def test_history_crosses_utc_midnight_only_when_needed(
    client, monkeypatch, hour, expected
):
    now = datetime(2026, 3, 1, hour, 0, 30, tzinfo=UTC)
    monkeypatch.setattr(market, "datetime", Mock(now=lambda tz: now))
    reads = AsyncMock(return_value="batch")
    monkeypatch.setattr(market, "read_history_trades", reads)
    market.kx.q.return_value.py.return_value = {
        "timestamp": [now.replace(tzinfo=None) - timedelta(seconds=1)],
        "price": [123.0],
    }
    response = client.get("/market/history?seconds=60")
    assert response.json()["points"][0]["price"] == 123.0
    assert reads.await_count == expected
    assert reads.await_args_list[0].args[1] == market.RDB_PORT
    if expected == 2:
        assert reads.await_args_list[1].args[1] == market.HDB_PORT


def test_live_and_archived_references_use_the_latest_available_value(client, query):
    now = datetime.now(UTC).replace(tzinfo=None)
    query.side_effect = [
        Mock(py=lambda: {"eventTime": [now], "price": [120.0]}),
        Mock(py=lambda: {"eventTime": [], "price": [], "tradeId": []}),
        Mock(
            py=lambda: {
                "eventTime": [now - timedelta(minutes=10)],
                "price": [100.0],
                "tradeId": [1],
            }
        ),
    ]
    assert client.get("/market/price").json()["change_10m_pct"] == pytest.approx(20.0)
    assert query.await_count == 3


def test_no_trades_yields_service_unavailable(client, query):
    query.return_value = Mock(py=lambda: {"price": []})
    assert client.get("/market/price").status_code == 503


def test_nonfinite_momentum_is_null_but_valid_volatility_remains(client, query):
    market.kx.q.return_value.py.return_value = {
        "quoteFresh": [True],
        "spreadBps": [1.0],
        "priceHistoryReady": [True],
        "momentum60sBps": [float("nan")],
        "volatility60sBps": [3.0],
    }
    response = client.get("/market/stats")
    assert response.status_code == 200
    assert response.json()["momentum_60s_bps"] is None
    assert response.json()["volatility_60s_bps"] == 3.0


def test_nonfinite_spread_cannot_be_displayed(client, query):
    market.kx.q.return_value.py.return_value = {
        "quoteFresh": [True],
        "spreadBps": [float("inf")],
    }
    assert client.get("/market/stats").status_code == 503

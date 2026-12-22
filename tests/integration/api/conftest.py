"""Exercise the ASGI app with a disposable log and a controlled q boundary."""

from unittest.mock import AsyncMock, Mock

import pytest


@pytest.fixture
def client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from api import main, health, prediction

    log = tmp_path / "live.db"
    for module in (health, prediction):
        monkeypatch.setattr(module, "PREDICTION_LOG", log)
    monkeypatch.setattr(
        main.kx, "AsyncQConnection", Mock(side_effect=ConnectionRefusedError)
    )
    monkeypatch.setattr(main.kx, "q", Mock())
    with TestClient(main.app) as http:
        yield http
    assert not main.app.state.connection_manager._clients


@pytest.fixture
def query(monkeypatch):
    from api import market

    query = AsyncMock()
    context = AsyncMock()
    context.__aenter__.return_value = query
    monkeypatch.setattr(market.kx, "AsyncQConnection", Mock(return_value=context))
    return query

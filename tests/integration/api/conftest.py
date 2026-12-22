"""Keep native q objects out of the ASGI client's worker thread.

Only the API imports need a stand-in on machines without PyKX. The system
tests launch the unmodified app in a new process with real IPC.
"""

from contextlib import asynccontextmanager
from importlib.util import find_spec
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.testclient import TestClient


with pytest.MonkeyPatch.context() as imports:
    if find_spec("pykx") is None:
        imports.setitem(sys.modules, "pykx", SimpleNamespace(Table=object))
    from api import main, health, market, prediction


def identity(value):
    return value


@pytest.fixture
def client(tmp_path, monkeypatch):
    log = tmp_path / "live.db"
    for module in (health, prediction):
        monkeypatch.setattr(module, "PREDICTION_LOG", log)
    adapter = SimpleNamespace(
        AsyncQConnection=Mock(side_effect=ConnectionRefusedError),
        PyKXException=RuntimeError,
        SymbolAtom=identity,
        TimespanAtom=identity,
        TimestampAtom=identity,
        q=Mock(),
    )
    for module in (main, health, market):
        monkeypatch.setattr(module, "kx", adapter)
    with TestClient(main.app) as http:
        yield http
    assert not main.app.state.connection_manager._clients


@pytest.fixture
def query(client, monkeypatch):
    execute = AsyncMock()

    @asynccontextmanager
    async def connect(**kwargs):
        yield execute

    monkeypatch.setattr(market.kx, "AsyncQConnection", connect)
    return execute

"""Set the collector's PyKX threading mode before any test imports PyKX."""

import os
import shutil
from pathlib import Path

import pytest

os.environ["PYKX_THREADING"] = "1"


@pytest.fixture
def isolated_config(tmp_path, monkeypatch):
    """Keep subprocess fixtures independent of local settings and real data."""
    for key in os.environ.copy():
        if key.startswith("RQI_"):
            monkeypatch.delenv(key)
    root = Path(__file__).resolve().parents[1]
    shutil.copytree(
        root / "config",
        tmp_path / "config",
        ignore=shutil.ignore_patterns("local.json", "__pycache__"),
    )
    return tmp_path / "config/local.json"


@pytest.fixture(scope="session", autouse=True)
def close_pykx_thread():
    import sys

    yield
    if "pykx" in sys.modules:
        sys.modules["pykx"].shutdown_thread()


@pytest.fixture
def trade():
    return {
        "exchange": "kraken",
        "symbol": "BTC/USD",
        "trade_id": 123,
        "exchange_timestamp": "2026-11-28T12:00:00.123456789Z",
        "received_timestamp": "2026-11-28T12:00:00.124000+00:00",
        "price": "95000.0",
        "quantity": "0.002",
        "side": "buy",
    }


def pytest_collection_modifyitems(items):
    for item in items:
        if "qdb" in item.fixturenames:
            item.add_marker(pytest.mark.q)

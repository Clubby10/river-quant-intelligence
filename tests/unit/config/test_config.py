"""Configuration checks without a running pipeline or local overrides."""

import json
import subprocess
import sys

import pytest

from config import ROOT, load_settings


def test_defaults(tmp_path):
    settings = load_settings(tmp_path / "missing.json", {})
    assert settings.network.api_url == "http://127.0.0.1:8000"
    assert settings.network.frontend_url == "http://127.0.0.1:5173"
    assert settings.paths.prediction_log == ROOT / "data/predictions/live.sqlite3"
    assert settings.inference.model == ROOT / "data/models/calibrated_5s_v1.joblib"


def test_precedence_and_relative_paths(tmp_path):
    local = tmp_path / "local.json"
    local.write_text(
        json.dumps(
            {
                "network": {"tp_port": 6100, "rdb_port": 6101},
                "paths": {"data_dir": str(tmp_path)},
            }
        )
    )
    settings = load_settings(local, {"RQI_NETWORK_RDB_PORT": "6201"})
    assert settings.network.tp_port == 6100
    assert settings.network.rdb_port == 6201
    assert settings.network.hdb_port == 5012
    assert settings.paths.prediction_log == tmp_path / "predictions/live.sqlite3"


@pytest.mark.parametrize(
    "override",
    [
        {"network": {"tp_port": value}}
        for value in (0, -1, 65536, True, 5001, 1.5, "6100")
    ]
    + [
        {"network": {"invalid": 5010}},
        {"typo": {}},
        {"paths": {"data_dir": ""}},
        {"frontend": {"history_seconds": 3601}},
        {"exchange": {"symbol": "ETH/USD"}},
        {"ingestion": {"retry_seconds": 31}},
        {"api": {"market_interval_seconds": float("nan")}},
    ],
)
def test_invalid_settings(tmp_path, override):
    local = tmp_path / "local.json"
    local.write_text(json.dumps(override))
    with pytest.raises(ValueError):
        load_settings(local, {})


def test_invalid_environment(tmp_path):
    with pytest.raises(ValueError, match="RQI_NETWORK_API_PORT"):
        load_settings(tmp_path / "missing.json", {"RQI_NETWORK_API_PORT": "no"})


def test_process_adapters_share_local_settings(tmp_path, isolated_config, monkeypatch):
    isolated_config.write_text(
        json.dumps(
            {
                "network": {
                    "host": "127.0.0.2",
                    "tp_port": 6010,
                    "rdb_port": 6001,
                    "hdb_port": 6012,
                    "rollover_port": 6013,
                    "api_port": 8100,
                    "frontend_port": 5273,
                },
                "paths": {"data_dir": "test data"},
                "frontend": {"history_seconds": 180},
            }
        )
    )
    monkeypatch.setenv("RQI_NETWORK_API_PORT", "8200")

    def read(*args):
        return json.loads(
            subprocess.check_output(
                [sys.executable, "-m", "config", *args],
                cwd=tmp_path,
                text=True,
            )
        )

    assert read()["rollover_port"] == 6013
    q = read("q")
    assert q["tp"] == "127.0.0.2:6010"
    assert q["rdb"] == "127.0.0.2:6001"
    assert q["hdb"] == "127.0.0.2:6012"
    assert q["data"] == str(tmp_path / "test data")
    vite = read("frontend")
    assert vite["api"] == "http://127.0.0.2:8200"
    assert vite["port"] == 5273
    assert vite["dashboard"]["history_seconds"] == 180
    assert set(vite["dashboard"]) == {
        "history_seconds",
        "refresh_ms",
        "retry_ms",
        "max_retry_ms",
    }


def test_dataset_source_and_explicit_port(tmp_path, monkeypatch):
    from scripts import generate_dataset

    config = load_settings(
        tmp_path / "missing.json",
        {
            "RQI_NETWORK_RDB_PORT": "6001",
            "RQI_NETWORK_HDB_PORT": "6012",
        },
    )
    monkeypatch.setattr(generate_dataset, "settings", config)
    historical = [
        "--source",
        "hdb",
        "--start",
        "2026-01-01T00:00:00Z",
        "--validation-start",
        "2026-01-01T01:00:00Z",
        "--test-start",
        "2026-01-01T02:00:00Z",
        "--end",
        "2026-01-01T03:00:00Z",
    ]
    assert generate_dataset.parse_args([]).port == 6001
    assert generate_dataset.parse_args(historical).port == 6012
    assert generate_dataset.parse_args(historical + ["--port", "7000"]).port == 7000


@pytest.mark.parametrize(
    "content",
    [
        "{",
        "[]",
        '{"network": 42}',
        '{"network":{"host":"0.0.0.0"}}',
        '{"frontend":{"retry_ms":31000}}',
        '{"exchange":{"url":"http://example.com"}}',
    ],
)
def test_invalid_file_and_cross_field_constraints(tmp_path, content):
    local = tmp_path / "local.json"
    local.write_text(content)
    with pytest.raises(ValueError):
        load_settings(local, {})

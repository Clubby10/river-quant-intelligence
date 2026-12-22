"""Check standalone launch arguments without replacing the pytest process."""

import json
import os
from unittest.mock import Mock

import pytest

from config import __main__ as cli


@pytest.mark.parametrize(
    "name,script,port",
    [
        ("tp", "tickerplant", "tp_port"),
        ("db", "start", "rdb_port"),
        ("rdb", "rdb", "rdb_port"),
        ("rollover", "rollover", "rollover_port"),
        ("hdb", "hdb", "hdb_port"),
    ],
)
def test_q_launcher_uses_resolved_ports(tmp_path, monkeypatch, name, script, port):
    execute = Mock()
    monkeypatch.setattr(cli, "data", tmp_path)
    monkeypatch.setattr(os, "execvp", execute)
    monkeypatch.setenv("RQI_PATHS_DATA_DIR", str(tmp_path))
    cli.main(name)
    execute.assert_called_once_with(
        "q", ["q", f"q/{script}.q", "-p", str(getattr(cli.network, port))]
    )
    if name == "tp":
        assert (tmp_path / "tp").is_dir()
    elif name != "db":
        assert {p.name for p in tmp_path.iterdir()} == {
            "hdb",
            "late",
            "quote_hdb",
            "quote_late",
        }


def test_uvicorn_cli_options_forwarded(monkeypatch):
    monkeypatch.setenv("UVICORN_HOST", "")
    monkeypatch.setenv("UVICORN_PORT", "")
    execute = Mock()
    monkeypatch.setattr(os, "execv", execute)
    cli.main("api", "--port", "6200")
    assert execute.call_args.args[1][-2:] == ["--port", "6200"]
    assert os.environ["UVICORN_PORT"] == str(cli.network.api_port)
    assert os.environ["UVICORN_HOST"] == cli.network.host


@pytest.mark.parametrize(
    "command,required",
    [("network", "tp_port"), ("q", "rdb"), ("frontend", "dashboard")],
)
def test_inspection_is_json(command, required, capsys):
    cli.main(command)
    assert required in json.loads(capsys.readouterr().out)


def test_unknown_service_rejected():
    with pytest.raises(SystemExit):
        cli.main("unknown")

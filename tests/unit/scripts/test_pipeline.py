"""Exercise the supervisor without launching processes or signalling real PIDs."""

import signal
import subprocess
import sys
from unittest.mock import MagicMock, Mock, call

import pytest

pytestmark = pytest.mark.pykx
pytest.importorskip("pykx")

from scripts import start_pipeline as launcher


@pytest.fixture
def supervisor(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher, "LOG_DIR", tmp_path / "logs")
    monkeypatch.setattr(launcher, "RUN_DIR", tmp_path / "run")
    return launcher.Pipeline(startup_timeout=1)


def test_missing_q_does_not_start_children(supervisor, monkeypatch):
    monkeypatch.setattr(launcher.shutil, "which", lambda name: None)
    with pytest.raises(RuntimeError, match="Cannot find q"):
        supervisor.preflight()
    assert not supervisor.children


@pytest.mark.parametrize(
    "reply,message", [([43, True], "belongs to PID"), ([42], "Unexpected readiness")]
)
def test_readiness_rejects_wrong_process_or_shape(
    supervisor, monkeypatch, reply, message
):
    connection = MagicMock()
    connection.return_value.__enter__.return_value.return_value.py.return_value = reply
    monkeypatch.setattr(launcher.kx, "SyncQConnection", connection)
    with pytest.raises(RuntimeError, match=message):
        supervisor.wait_ready(launcher.SERVICES[0], Mock(pid=42))


def test_readiness_retries_temporary_failures(supervisor, monkeypatch):
    connection = MagicMock()
    connection.return_value.__enter__.return_value.side_effect = [
        OSError("starting"),
        Mock(py=lambda: [42, False]),
        Mock(py=lambda: [42, True]),
    ]
    monkeypatch.setattr(launcher.kx, "SyncQConnection", connection)
    monkeypatch.setattr(launcher.time, "sleep", Mock())
    supervisor.wait_ready(launcher.SERVICES[0], Mock(pid=42))
    assert connection.call_count == 3


def test_child_failure_and_stop_request(supervisor):
    supervisor.children = [("rdb", Mock(poll=lambda: 3))]
    with pytest.raises(RuntimeError, match="rdb exited with code 3"):
        supervisor.check_children()
    supervisor.request_stop(signal.SIGINT, None)
    with pytest.raises(launcher.ShutdownRequested):
        supervisor.check_children()


def test_shutdown_reverses_order_and_escalates_on_timeout(supervisor, monkeypatch):
    kill = Mock()
    monkeypatch.setattr(launcher.os, "killpg", kill)
    database, collector = Mock(pid=1), Mock(pid=2)
    database.poll.return_value = collector.poll.return_value = None
    database.wait.side_effect = [subprocess.TimeoutExpired("q", 10), 0]
    supervisor.children = [("rdb", database), ("collector", collector)]
    supervisor.shutdown()
    assert kill.call_args_list == [
        call(2, signal.SIGINT),
        call(1, signal.SIGTERM),
        call(1, signal.SIGKILL),
    ]
    for process in (collector, database):
        process.stdin.close.assert_called_once()


@pytest.mark.parametrize("mode", [[], ["--db-only"], ["--dashboard"]])
def test_startup_modes_and_cleanup(supervisor, monkeypatch, mode):
    pipeline = MagicMock()
    pipeline.monitor.side_effect = launcher.ShutdownRequested
    monkeypatch.setattr(launcher, "Pipeline", lambda timeout: pipeline)
    monkeypatch.setattr(launcher.signal, "signal", Mock())
    monkeypatch.setattr(sys, "argv", ["start_pipeline", *mode])
    monkeypatch.setattr(launcher.shutil, "which", lambda program: program)
    monkeypatch.setattr(launcher.socket, "socket", MagicMock())
    monkeypatch.setattr(launcher.Path, "is_file", lambda path: True)
    assert launcher.main() == 0
    assert pipeline.start_database.call_args_list == [
        call(s) for s in launcher.SERVICES
    ]
    assert pipeline.start_collector.called == ("--db-only" not in mode)
    assert pipeline.start_dashboard.called == ("--dashboard" in mode)
    pipeline.shutdown.assert_called_once()


def test_dashboard_checks_both_urls(supervisor, monkeypatch):
    monkeypatch.setattr(supervisor, "start_process", Mock())
    monkeypatch.setattr(supervisor, "wait_http", Mock())
    supervisor.start_dashboard()
    assert supervisor.wait_http.call_args_list == [
        call(launcher.NETWORK.api_url + "/openapi.json"),
        call(launcher.NETWORK.frontend_url + "/"),
    ]


def test_supervisor_rejects_occupied_port_before_launch(supervisor, monkeypatch):
    import socket

    with socket.socket() as occupied:
        occupied.bind((launcher.NETWORK.host, 0))
        occupied.listen()
        port = occupied.getsockname()[1]
        service = launcher.Service("rdb", "start_rdb.sh", port, "")
        monkeypatch.setattr(launcher, "SERVICES", [service])
        monkeypatch.setattr(launcher.shutil, "which", lambda name: name)
        with pytest.raises(RuntimeError, match="unavailable"):
            supervisor.preflight()
    assert not supervisor.children


def test_start_database_records_command_and_checks_readiness(supervisor, monkeypatch):
    supervisor.children.clear()
    monkeypatch.setattr(launcher.shutil, "which", lambda name: name)
    monkeypatch.setattr(launcher.socket, "socket", MagicMock())
    monkeypatch.setattr(launcher.subprocess, "Popen", Mock())
    monkeypatch.setattr(supervisor, "wait_ready", Mock())
    supervisor.preflight()
    service = launcher.SERVICES[0]
    supervisor.start_database(service)
    child = launcher.subprocess.Popen.return_value
    assert supervisor.children == [(service.name, child)]
    supervisor.wait_ready.assert_called_once_with(service, child)
    assert launcher.subprocess.Popen.call_args.kwargs["start_new_session"]
    assert (launcher.LOG_DIR / f"{service.name}.log").is_file()


def test_http_wait_retries_then_returns(supervisor, monkeypatch):
    result = MagicMock()
    result.__enter__.return_value.status = 200
    monkeypatch.setattr(launcher, "urlopen", Mock(side_effect=[OSError(), result]))
    monkeypatch.setattr(launcher.time, "sleep", Mock())
    supervisor.wait_http("http://localhost/")
    assert launcher.urlopen.call_count == 2

"""Run the real supervisor against a private data root and local sockets."""

import json
import os
import signal
import socket
import subprocess
import time
from contextlib import ExitStack, contextmanager
from urllib.request import urlopen

from config import ROOT


def free_ports():
    with ExitStack() as stack:
        ports = {}
        for name in ("tp", "rdb", "hdb", "rollover", "api", "frontend"):
            sock = stack.enter_context(socket.socket())
            sock.bind(("127.0.0.1", 0))
            ports[name] = sock.getsockname()[1]
        return ports


class TestStack:
    __test__ = False

    def __init__(self, tmp_path, model, exchange):
        self.data = tmp_path / "market data"
        self.output = tmp_path / "supervisor.log"
        self.ports = free_ports()
        self.url = f"http://127.0.0.1:{self.ports['frontend']}"
        self.env = os.environ.copy()
        self.env.pop("PYKX_THREADING", None)
        defaults = json.loads((ROOT / "config/defaults.json").read_text())
        for section, values in defaults.items():
            for key, value in values.items():
                self.env[f"RQI_{section}_{key}".upper()] = str(value)
        for name, port in self.ports.items():
            self.env[f"RQI_NETWORK_{name.upper()}_PORT"] = str(port)
        self.env.update(
            RQI_PATHS_DATA_DIR=str(self.data),
            RQI_PATHS_PREDICTION_LOG="custom/live.db",
            RQI_INFERENCE_MODEL=str(model),
            RQI_EXCHANGE_URL=exchange,
            RQI_PIPELINE_ROLLOVER_MS="500",
            NO_PROXY="localhost,127.0.0.1",
        )

    def request(self, path):
        with urlopen(self.url + "/api" + path, timeout=4) as response:
            return json.load(response)

    def diagnostics(self):
        files = [self.output, *(self.data / "logs").glob("*.log")]
        return "\n".join(f"{file.name}: {file.read_text()[-1500:]}" for file in files)

    @contextmanager
    def running(self, dashboard=True):
        command = (
            ["bash", "start.sh"]
            if dashboard
            else ["bash", "scripts/start_pipeline.sh", "--db-only"]
        )
        with self.output.open("w") as log:
            proc = subprocess.Popen(
                command + ["--startup-timeout", "20"],
                cwd=ROOT,
                env=self.env,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        try:
            deadline = time.monotonic() + 45
            while "Pipeline process started" not in self.output.read_text():
                if proc.poll() is not None or time.monotonic() > deadline:
                    raise AssertionError(self.diagnostics())
                time.sleep(0.1)
            yield proc
        finally:
            if proc.poll() is None:
                proc.send_signal(signal.SIGTERM)
            try:
                proc.wait(timeout=25)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                raise AssertionError(self.diagnostics())
        assert proc.returncode == 0, self.diagnostics()
        for name, port in self.ports.items():
            with socket.socket() as sock:
                assert sock.connect_ex(("127.0.0.1", port)) != 0, (
                    f"{name} still running"
                )

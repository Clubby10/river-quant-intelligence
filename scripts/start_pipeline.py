"""Start and supervise data collection and storage."""

import argparse
import fcntl
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

from dataclasses import dataclass
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import ROOT as PROJECT_ROOT, settings
import pykx as kx
from pykx.exceptions import QError

NETWORK = settings.network
LOG_DIR = settings.paths.data_dir / "logs"
RUN_DIR = settings.paths.data_dir / "run"

@dataclass(frozen=True)
class Service:
    name: str
    script: str
    port: int 
    readiness_query: str

SERVICES = (
    Service(
        "tickerplant",
        "start_tp.sh",
        NETWORK.tp_port,
        "(.z.i;.tp.logCount>=0)",
    ),
    Service(
        "rdb",
        "start_rdb.sh",
        NETWORK.rdb_port,
        "(.z.i;.rdb.replayed>=0)",
    ),
    Service(
        "hdb",
        "start_hdb.sh",
        NETWORK.hdb_port,
        "(.z.i;100h=type .hdb.tradesForDay)",
    ),
    Service(
        "rollover",
        "start_rollover.sh",
        NETWORK.rollover_port,
        "(.z.i;100h=type .rollover.tick)",
    ),
)

class ShutdownRequested(Exception):
    pass

class Pipeline:
    def __init__(self, startup_timeout: int) -> None:
        self.startup_timeout = startup_timeout
        self.children: list[tuple[str, subprocess.Popen]] = []
        self.stop_requested = False

    def request_stop(self, signum, frame) -> None:
        self.stop_requested = True

    def check_children(self) -> None:
        if self.stop_requested:
            raise ShutdownRequested
        
        for name, process in self.children:
            code = process.poll()

            if code is not None:
                raise RuntimeError(f"{name} exited with code {code}. " f"Check {LOG_DIR / f'{name}.log'}")
            
    def preflight(self) -> None:
        self.check_children()

        if shutil.which("q") is None:
            raise RuntimeError("Cannot find q on PATH.")
        
        for service in SERVICES:
            script = PROJECT_ROOT / "scripts" / service.script

            if not script.is_file():
                raise RuntimeError(f"Missing startup script: {script}")
            
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

                try:
                    probe.bind((NETWORK.host, service.port))
                except OSError as error:
                    raise RuntimeError(f"Port {service.port} for {service.name} " "is unavailable. Stop the existing service first.") from error
                
        LOG_DIR.mkdir(parents=True, exist_ok=True)

    def start_process(self, name: str, command: list[str],) -> subprocess.Popen:
        self.check_children()
        log_path = LOG_DIR / f"{name}.log"

        with log_path.open("ab", buffering=0) as output:
            timestamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(),)
            output.write(f"\n--- Starting {name} at {timestamp} ---\n".encode())

            process = subprocess.Popen(command,
                                       cwd=PROJECT_ROOT,
                                       stdin=subprocess.PIPE,
                                       stdout=output,
                                       stderr=subprocess.STDOUT,
                                       start_new_session=True,)
            
            self.children.append((name, process))
            print(f"Started {name}: PID {process.pid}; log: {log_path}")
            return process
        
    def start_database(self, service: Service) -> None:
        process = self.start_process(service.name, ["bash", str(PROJECT_ROOT / "scripts" / service.script)],)
        self.wait_ready(service, process)

    def start_collector(self) -> None:
        self.start_process("collector", [sys.executable, "-u", "-m", "ingestion.collect_trades"],)

    def wait_ready(self, service: Service, process: subprocess.Popen,) -> None:
        deadline = time.monotonic() + self.startup_timeout
        last_error = "No successful response yet."

        while time.monotonic() < deadline:
            self.check_children()

            try:
                with kx.SyncQConnection(host=NETWORK.host, port=service.port, timeout=1.0, connection_timeout=1.0, reconnection_attempts=-1,) as connection:
                    result = connection(service.readiness_query).py()

            except (OSError, QError, RuntimeError) as error:
                last_error = str(error)

            else:
                if not isinstance(result, list) or len(result) != 2:
                    raise RuntimeError(
                        f"Unexpected readiness response from {service.name}: "
                        f"{result!r}"
                    )

                pid, ready = result

                if pid != process.pid:
                    raise RuntimeError(
                        f"Port {service.port} belongs to PID {pid}, "
                        f"not the {service.name} process we started."
                    )

                if ready is True:
                    self.check_children()
                    print(f"Ready: {service.name} on port {service.port}")
                    return

                last_error = "Service answered but is not ready."

            time.sleep(settings.pipeline.q_poll_seconds)

        raise RuntimeError(
            f"{service.name} did not become ready within "
            f"{self.startup_timeout}s: {last_error}. "
            f"Check {LOG_DIR / f'{service.name}.log'}"
        )
        
    def wait_http(self, url: str) -> None:
        deadline = time.monotonic() + self.startup_timeout
        while time.monotonic() < deadline:
            self.check_children()
            try:
                with urlopen(url, timeout=1) as response:
                    if response.status == 200:
                        self.check_children()
                        return
            except OSError:
                pass
            time.sleep(settings.pipeline.http_poll_seconds)
        raise RuntimeError(f"Timed out waiting for {url}. Check {LOG_DIR}")

    def start_dashboard(self) -> None:
        self.start_process("inference", ["bash", "scripts/start_live.sh"])
        self.start_process("api", ["bash", "scripts/start_api.sh"])
        self.wait_http(f"{NETWORK.api_url}/openapi.json")
        self.start_process("frontend", [
            "node", "frontend/node_modules/vite/bin/vite.js", "frontend",
        ])
        self.wait_http(f"{NETWORK.frontend_url}/")
        print(f"Dashboard: {NETWORK.frontend_url}/   API: {NETWORK.api_url}/docs")

    def monitor(self) -> None:
        print("Pipeline process started. Press Ctrl+C to stop.")
        print(f"Process output is in {LOG_DIR}")

        while True:
            self.check_children()
            time.sleep(0.25)

    def shutdown(self) -> None:
        if not self.children:
            return
        
        print("Stopping pipeline...")

        for name, process in reversed(self.children):
            try:
                if process.poll() is None:
                    first_signal = (signal.SIGINT if name == "collector" else signal.SIGTERM)

                    try:
                        os.killpg(process.pid, first_signal)
                    except ProcessLookupError:
                        pass

                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        print(f"{name} did not stop; forcing termination.")

                        try:
                            os.killpg(process.pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass

                        process.wait()

                print(f"Stopped {name}: exit code {process.returncode}")

            finally:
                if process.stdin is not None:
                    process.stdin.close()

def main() -> int:
    parser = argparse.ArgumentParser(description="Start and supervise data collection and storage.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dashboard", action="store_true", help="Also run inference, FastAPI and Vite.")
    mode.add_argument(
        "--db-only",
        action="store_true",
        help="Start the four q services without the Kraken collector.",
    )
    parser.add_argument(
        "--startup-timeout",
        type=int,
        default=settings.pipeline.startup_timeout_seconds,
        help="Maximum readiness wait per q service, in seconds.",
    )
    args = parser.parse_args()

    if args.startup_timeout < 1:
        parser.error("--startup-timeout must be positive")

    pipeline = Pipeline(args.startup_timeout)

    signal.signal(signal.SIGINT, pipeline.request_stop)
    signal.signal(signal.SIGTERM, pipeline.request_stop)

    try:
        RUN_DIR.mkdir(parents=True, exist_ok=True)

        with (RUN_DIR / "pipeline.lock").open("a+") as lock_file:
            try:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB,)

            except BlockingIOError as error:
                raise RuntimeError("Another pipeline launcher is already running.") from error
            
            try:
                pipeline.preflight()
                if args.dashboard:
                    if not shutil.which("node"):
                        raise RuntimeError("Node.js is missing from PATH.")
                    if not (PROJECT_ROOT / "frontend/node_modules/vite/bin/vite.js").is_file():
                        raise RuntimeError("Run npm ci in frontend first.")
                    for port in (NETWORK.api_port, NETWORK.frontend_port):
                        with socket.socket() as probe:
                            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                            probe.bind((NETWORK.host, port))

                for service in SERVICES:
                    pipeline.start_database(service)

                if not args.db_only:
                    pipeline.start_collector()
                if args.dashboard:
                    pipeline.start_dashboard()

                pipeline.monitor()
                
            finally:
                pipeline.shutdown()

    except ShutdownRequested:
        print("Pipeline stopped.")
        return 0
    
    except (OSError, RuntimeError) as error:
        print(f"Pipeline failed: {error}", file=sys.stderr)
        return 1
    
if __name__ == "__main__":
    raise SystemExit(main())



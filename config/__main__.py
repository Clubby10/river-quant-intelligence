"""Small process adapters for the shell launchers, q and Vite."""

import json
import os
import sys
from dataclasses import asdict

from . import ROOT, settings

network = settings.network
data = settings.paths.data_dir
services = {
    "tp": ("tickerplant", network.tp_port),
    "rdb": ("rdb", network.rdb_port),
    "hdb": ("hdb", network.hdb_port),
    "rollover": ("rollover", network.rollover_port),
    "db": ("start", network.rdb_port),
}


def main(command: str = "network", *args: str) -> None:
    if command == "network":
        print(json.dumps(asdict(network), indent=2))
    elif command == "q":
        print(json.dumps({
            "data": str(data),
            "host": network.host,
            "tp": f"{network.host}:{network.tp_port}",
            "rdb": f"{network.host}:{network.rdb_port}",
            "hdb": f"{network.host}:{network.hdb_port}",
            "rolloverMs": settings.pipeline.rollover_ms,
        }))
    elif command == "frontend":
        print(json.dumps({
            "host": network.host,
            "port": network.frontend_port,
            "api": network.api_url,
            "dashboard": asdict(settings.frontend),
        }))
    elif command == "api":
        # Uvicorn gives explicit CLI options priority over environment defaults.
        os.environ["UVICORN_HOST"] = network.host
        os.environ["UVICORN_PORT"] = str(network.api_port)
        os.execv(sys.executable, [sys.executable, "-m", "uvicorn", "api.main:app", *args])
    elif command in services:
        script, port = services[command]
        # Keep recovery subprocesses on the same root for the life of this service.
        os.environ["RQI_PATHS_DATA_DIR"] = str(data)
        data.mkdir(parents=True, exist_ok=True)
        if command == "tp":
            (data / "tp").mkdir(exist_ok=True)
        elif command != "db":
            for name in ("hdb", "late", "quote_hdb", "quote_late"):
                (data / name).mkdir(exist_ok=True)
        # Preserve the supervised PID through Bash, Python and q.
        os.execvp("q", ["q", f"q/{script}.q", "-p", str(port)])
    else:
        raise SystemExit("Choose network, q, frontend, api, tp, rdb, hdb, rollover or db")


if __name__ == "__main__":
    os.chdir(ROOT)
    main(*sys.argv[1:])

"""Build a verified q dataset from RDB or archived HDB observations

RDB mode support automatic recent windows
HDB mode need explicit UTC split coundaris

Run with --help for automatic-window and explicit UTC-boundary options.

.venv/bin/python scripts/generate_dataset.py --minutes 10
"""

import argparse
from datetime import datetime, timezone
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import ROOT, settings


def utc_timestamp(value: str) -> datetime:
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Use an ISO timestamp, e.g. 2026-12-02T01:00:00Z") from exc
    if result.tzinfo is None or result.microsecond:
        raise argparse.ArgumentTypeError("Include a timezone and use whole seconds")
    return result.astimezone(timezone.utc)


def positive_seconds(value: str) -> int:
    result = int(value)
    if result <= 0:
        raise argparse.ArgumentTypeError("Must be positive")
    return result


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", default=settings.exchange.symbol)
    parser.add_argument("--source", choices=("rdb", "hdb"), default="rdb",)
    parser.add_argument("--port", type=int, help="Override the configured port for the selected source",)
    parser.add_argument("--minutes", type=positive_seconds, default=60,
                        help="Maximum recent window in automatic mode (default: 60 minutes)")
    parser.add_argument("--max-quote-age", type=positive_seconds, default=5,
                        help="Maximum quote age in seconds (default: 5)")
    parser.add_argument("--threshold-bps", type=float, default=0.25)
    parser.add_argument("--output", type=Path,
                        help="Optional filename; default: <data_dir>/datasets/<symbol>_v<next number>")
    
    for name in ("start", "validation-start", "test-start", "end"):
        parser.add_argument("--" + name, type=utc_timestamp)
    args = parser.parse_args(argv)

    if args.port is None:
        args.port = settings.network.hdb_port if args.source == "hdb" else settings.network.rdb_port
    bounds = [args.start, args.validation_start, args.test_start, args.end]

    if any(x is not None for x in bounds):
        if not all(x is not None for x in bounds):
            parser.error("Explicit mode requires --start, --validation-start, --test-start and --end")
        if not all(a < b for a, b in zip(bounds, bounds[1:])):
            parser.error("Timestamp boundaries must increase")
        if args.end > datetime.now(timezone.utc):
            parser.error("--end must be in the past")

    if args.source == "hdb":
        if not all(x is not None for x in bounds):
            parser.error("HDB datasets require all four explicit boundaries")
        midnight = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        if args.end > midnight:
            parser.error("HDB dataset must end by the start of the current UTC day")
    
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if not math.isfinite(args.threshold_bps) or args.threshold_bps < 0:
        parser.error("--threshold-bps must be finite and nonnegative")
    if not args.symbol.strip():
        parser.error("--symbol must not be empty")
    return args


def publish_sequential(staged: Path, directory: Path, symbol: str) -> Path:
    """Publish after the highest existing version, without overwriting races."""
    prefix = re.sub(r"[^a-z0-9]+", "_", symbol.lower()).strip("_") or "dataset"
    pattern = re.compile(re.escape(prefix) + r"_v([0-9]+)")
    versions = [int(match.group(1)) for entry in directory.iterdir()
                if (match := pattern.fullmatch(entry.name))]
    version = max(versions, default=0) + 1
    while True:
        output = directory / f"{prefix}_v{version}"
        try:
            os.link(staged, output)
            return output
        except FileExistsError:
            version += 1


def main(argv=None) -> int:
    args = parse_args(argv)
    executable = shutil.which("q")
    if executable is None:
        print("Error: q is not on PATH. Use the same environment as your pipeline.", file=sys.stderr)
        return 1
    output = args.output
    if output is not None and not output.is_absolute():
        output = ROOT / output
    directory = output.parent if output is not None else settings.paths.data_dir / "datasets"
    try:
        if output is not None and (output.exists() or output.is_symlink()):
            raise FileExistsError(f"Refusing to overwrite {output}")
        directory.mkdir(parents=True, exist_ok=True)
        # q saves and verifies a staging file. A hard link publishes it without
        # overwriting a dataset created concurrently under the same name.
        with tempfile.TemporaryDirectory(prefix=".dataset-", dir=directory) as temporary:
            staged = Path(temporary) / "bundle"
            env = os.environ.copy()
            env.update({
                "RQI_DATASET_SYMBOL": args.symbol,
                "RQI_DATASET_PORT": str(args.port),
                "RQI_DATASET_MINUTES": str(args.minutes),
                "RQI_DATASET_MAX_AGE": str(args.max_quote_age),
                "RQI_DATASET_THRESHOLD": str(args.threshold_bps),
                "RQI_DATASET_OUTPUT": str(staged),
                "RQI_DATASET_SOURCE": args.source,
            })
            for key, value in zip(("START", "VALIDATION", "TEST", "END"),
                                  (args.start, args.validation_start, args.test_start, args.end)):
                env["RQI_DATASET_" + key] = value.strftime("%Y.%m.%dD%H:%M:%S") if value else ""
            result = subprocess.run(
                [executable, "q/generate_dataset.q", "-q"], cwd=ROOT, env=env,
                stdin=subprocess.DEVNULL, timeout=300,
            )
            if result.returncode:
                return 1
            if output is None:
                output = publish_sequential(staged, directory, args.symbol)
            else:
                os.link(staged, output)
        print(f"Saved and verified: {output}")
        return 0
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"Dataset generation failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

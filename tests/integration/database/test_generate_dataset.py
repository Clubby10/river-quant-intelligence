"""Exercise the CLI against a small isolated q RDB, without market services."""

import json
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
Q = shutil.which("q")


def test_incomplete_explicit_bounds_are_rejected():
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/generate_dataset.py"),
            "--start",
            "2026-11-30T12:00:00Z",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 2
    assert "Explicit mode requires" in result.stderr


@pytest.mark.q
@pytest.mark.skipif(Q is None, reason="q executable is required")
def test_cli_automatic_and_explicit_generation(tmp_path, isolated_config):
    # Copy only code: this test must never depend on the user's data/gaps logs.
    shutil.copytree(ROOT / "q", tmp_path / "q")
    (tmp_path / "scripts").mkdir()
    shutil.copy(ROOT / "scripts/generate_dataset.py", tmp_path / "scripts")
    gaps = tmp_path / "data/gaps"
    gaps.mkdir(parents=True)
    events = [
        {
            "event": "gap_opened",
            "exchange": "kraken",
            "symbol": "BTC/USD",
            "gap_id": "test",
            "detected_at": "2026-11-30T11:59:59Z",
            "last_message_at": None,
        },
        {
            "event": "subscription_restored",
            "exchange": "kraken",
            "symbol": "BTC/USD",
            "gap_id": "test",
            "restored_at": "2026-11-30T12:00:00Z",
        },
    ]
    for name in ("quote_gaps.jsonl", "exchange_gaps.jsonl"):
        (gaps / name).write_text("".join(json.dumps(row) + "\n" for row in events))
    server = tmp_path / "server.q"
    server.write_text("""n:601;
times:2026.11.30D12:00:00+0D00:00:01*til n;
quotes:([]sym:n#`$"BTC/USD";receiveTime:times;eventTime:times;bid:n#99f;ask:n#101f;bidSize:n#1f;askSize:n#1f);
trades:([]sym:n#`$"BTC/USD";receiveTime:times;price:n#100f;size:n#1f);
""")
    archive_root = tmp_path / "data/hdb"
    (archive_root / "2026.11.30").mkdir(parents=True)

    with server.open("a") as script:
        script.write("\n.hdb.root:hsym `$" + json.dumps(str(archive_root)) + ";\n")
        script.write("""
.quoteArchive.days:{[]enlist 2026.11.30};

quotes:update quoteId:n?0Ng from quotes;
trades:update eventTime:receiveTime,tradeId:til n from trades;

.hdb.tradesForDay:{[day]trades};
.hdb.quotesForDay:{[day]quotes};
""")
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    process = subprocess.Popen(
        [Q, str(server), "-p", str(port), "-q"],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    try:
        for _ in range(100):
            if process.poll() is not None:
                pytest.fail(process.stderr.read().decode())
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.1):
                    break
            except OSError:
                time.sleep(0.02)
        else:
            pytest.fail("Fixture RDB did not start")

        command = [
            sys.executable,
            str(tmp_path / "scripts/generate_dataset.py"),
            "--port",
            str(port),
        ]
        automatic = subprocess.run(
            command + ["--minutes", "5", "--output", "data/auto"],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert automatic.returncode == 0, automatic.stdout + automatic.stderr
        assert "train     | 175" in automatic.stdout
        assert "validation| 55" in automatic.stdout
        assert "test      | 55" in automatic.stdout
        assert (tmp_path / "data/auto").is_file()

        original = (tmp_path / "data/auto").read_bytes()
        duplicate = subprocess.run(
            command + ["--output", "data/auto"],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert duplicate.returncode == 1
        assert "Refusing to overwrite" in duplicate.stderr
        assert (tmp_path / "data/auto").read_bytes() == original

        explicit = subprocess.run(
            command
            + [
                "--start",
                "2026-11-30T12:02:00Z",
                "--validation-start",
                "2026-11-30T12:04:00Z",
                "--test-start",
                "2026-11-30T12:06:00Z",
                "--end",
                "2026-11-30T12:08:00Z",
                "--output",
                "data/explicit",
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert explicit.returncode == 0, explicit.stdout + explicit.stderr
        assert "train     | 115" in explicit.stdout
        assert "validation| 115" in explicit.stdout
        assert "test      | 115" in explicit.stdout

        historical = subprocess.run(
            command
            + [
                "--source",
                "hdb",
                "--start",
                "2026-11-30T12:02:00Z",
                "--validation-start",
                "2026-11-30T12:04:00Z",
                "--test-start",
                "2026-11-30T12:06:00Z",
                "--end",
                "2026-11-30T12:08:00Z",
                "--output",
                "data/historical",
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )

        assert historical.returncode == 0, historical.stdout + historical.stderr
        assert "Source: hdb" in historical.stdout
        assert "train     | 115" in historical.stdout

        check = tmp_path / "verify_sources.q"

        check.write_text(
            "a:get hsym `$"
            + json.dumps(str(tmp_path / "data/explicit"))
            + ";\n"
            + "b:get hsym `$"
            + json.dumps(str(tmp_path / "data/historical"))
            + ";\n"
            + 'if[not a[`splits]~b[`splits];\'"Split mismatch"];\n'
            + 'if[not `hdb=b[`metadata]`source;\'"Wrong source"];\n'
            + "if[not `archiveCatalog in key b`metadata;"
            + '\'"Missing archive metadata"];\n'
            + "exit 0;\n"
        )

        verified = subprocess.run(
            [Q, str(check), "-q"],
            check=False,
            capture_output=True,
            text=True,
        )

        assert verified.returncode == 0, verified.stdout + verified.stderr

        # Continue beyond the highest version, ignore unrelated filenames,
        # and preserve earlier files even when the sequence contains gaps.
        datasets = tmp_path / "data/datasets"
        datasets.mkdir()
        (datasets / "btc_usd_v1").write_bytes(b"earlier dataset")
        (datasets / "btc_usd_v3").write_bytes(b"latest dataset")
        (datasets / "btc_usd_smoke_v99").write_bytes(b"unrelated")
        for version in (4, 5):
            generated = subprocess.run(
                command + ["--minutes", "5"],
                check=False,
                capture_output=True,
                text=True,
                timeout=30,
            )
            assert generated.returncode == 0, generated.stdout + generated.stderr
            assert (datasets / f"btc_usd_v{version}").is_file()
            assert f"btc_usd_v{version}" in generated.stdout
        assert (datasets / "btc_usd_v1").read_bytes() == b"earlier dataset"
        assert (datasets / "btc_usd_v3").read_bytes() == b"latest dataset"
    finally:
        process.terminate()
        try:
            process.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()


def test_hdb_requires_explicit_boundaries():
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/generate_dataset.py"),
            "--source",
            "hdb",
        ],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 2
    assert "HDB datasets require" in result.stderr

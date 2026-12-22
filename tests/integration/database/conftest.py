"""Exercise real q journals in an isolated directory without opening any ports."""

import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.fixture
def run_rdb(tmp_path, isolated_config):
    exe = shutil.which("q")
    if not exe:
        pytest.skip("q executable required")
    root = Path(__file__).resolve().parents[3]
    shutil.copytree(root / "q", tmp_path / "q")
    (tmp_path / "scripts").mkdir()
    shutil.copy(root / "scripts/recovery_stamp.py", tmp_path / "scripts")
    for name in ("tp", "hdb", "quote_hdb", "late", "quote_late"):
        (tmp_path / "data" / name).mkdir(parents=True)
    # Load production recovery functions without the live IPC subscription.
    source, startup, _ = (root / "q/rdb.q").read_text().partition("@[.rdb.start;")
    assert startup, "RDB startup boundary changed"

    def run(commands):
        (tmp_path / "check.q").write_text(
            source + "\n" + commands + '\n-1 "OK";\nexit 0;\n'
        )
        result = subprocess.run(
            [exe, "check.q", "-q"],
            cwd=tmp_path,
            timeout=15,
            check=False,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0 and "OK" in result.stdout, (
            result.stdout + result.stderr
        )
        return result.stdout

    return run

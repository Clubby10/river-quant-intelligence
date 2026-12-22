"""Standalone q assertions in temporary scripts, without a live database."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def run_q(tmp_path, body, error=None):
    executable = shutil.which("q")
    if not executable:
        pytest.skip("q executable is required")
    script = tmp_path / "case.q"
    script.write_text(
        '\\l q/features.q\nassert:{[ok]if[not ok;\'"assertion failed"]};\n'
        + body
        + '\n-1 "TEST PASSED";\nexit 0;\n'
    )
    result = subprocess.run(
        [executable, str(script), "-q"],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
        timeout=20,
        stdin=subprocess.DEVNULL,
        env={**os.environ, "RQI_PATHS_DATA_DIR": str(tmp_path / "data")},
    )
    output = result.stdout + result.stderr
    if error:
        assert result.returncode != 0 and error in output, output
    else:
        assert result.returncode == 0 and "TEST PASSED" in result.stdout, output
        assert "'" not in result.stderr, output

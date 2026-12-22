"""CLI validation, environment forwarding and atomic dataset publication."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from config import load_settings
from scripts import generate_dataset as cli


@pytest.mark.parametrize(
    "args",
    [
        ["--minutes", "0"],
        ["--max-quote-age", "-1"],
        ["--port", "65536"],
        ["--threshold-bps", "nan"],
        ["--threshold-bps", "-1"],
        ["--symbol", " "],
        ["--start", "bad"],
        ["--start", "2025-01-01T00:00:00"],
        ["--start", "2025-01-01T00:00:00Z"],
        ["--source", "hdb"],
    ],
)
def test_invalid_dataset_arguments(args):
    with pytest.raises(SystemExit) as error:
        cli.parse_args(args)
    assert error.value.code == 2


def test_custom_output_and_sequential_files(tmp_path, monkeypatch):
    config = load_settings(tmp_path / "none", {"RQI_PATHS_DATA_DIR": str(tmp_path)})
    monkeypatch.setattr(cli, "settings", config)
    monkeypatch.setattr(cli.shutil, "which", lambda program: "/test/q")

    def generate(cmd, *, env, cwd, **kwargs):
        assert cwd == cli.ROOT
        assert cmd == ["/test/q", "q/generate_dataset.q", "-q"]
        assert env["RQI_DATASET_SOURCE"] == "rdb"
        assert env["RQI_DATASET_PORT"] == "6400"
        Path(env["RQI_DATASET_OUTPUT"]).write_bytes(b"verified")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(cli.subprocess, "run", generate)
    for version in [1, 2]:
        assert cli.main(["--port", "6400"]) == 0
        assert (tmp_path / f"datasets/btc_usd_v{version}").read_bytes() == b"verified"
    named = ["--port", "6400", "--output", str(tmp_path / "nested/custom")]
    assert cli.main(named) == 0
    assert cli.main(named) == 1


def test_missing_q_never_publishes(tmp_path, monkeypatch):
    monkeypatch.setattr(cli.shutil, "which", lambda program: None)
    assert cli.main(["--output", str(tmp_path / "out")]) == 1
    assert not list(tmp_path.iterdir())

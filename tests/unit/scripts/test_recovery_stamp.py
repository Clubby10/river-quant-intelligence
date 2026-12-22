import runpy

from config import load_settings
import config


def test_fingerprint_detects_archived_file_changes(tmp_path, monkeypatch, capsys):
    settings = load_settings(
        tmp_path / "missing", {"RQI_PATHS_DATA_DIR": str(tmp_path)}
    )
    monkeypatch.setattr(config, "settings", settings)
    for child in ("hdb", "late", "quote_hdb", "quote_late"):
        (tmp_path / child).mkdir()
    partition = tmp_path / "hdb/2025.01.01"
    partition.mkdir()
    column = partition / "trades"
    column.write_bytes(b"original")

    def stamps():
        runpy.run_module("scripts.recovery_stamp", run_name="__main__")
        return capsys.readouterr().out.splitlines()

    old = stamps()
    assert stamps() == old
    column.write_bytes(b"changed partition")
    new = stamps()
    assert old[0] == new[0]
    assert old[1] != new[1]
    assert old[-1] == new[-1] == "end"

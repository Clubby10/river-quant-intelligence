import json
import sys

from config import load_settings
from ml import walk_forward
from tests.helpers.market import observations


def test_walk_forward_writes_report_to_configured_root(tmp_path, monkeypatch):
    rows = observations(360)
    splits = {
        "train": rows.iloc[:180],
        "validation": rows.iloc[190:260],
        "test": rows.iloc[270:],
    }
    metadata = {"bounds": [rows.predictionTime.iloc[0], rows.predictionTime.iloc[190]]}
    dataset = tmp_path / "bundle"
    dataset.write_bytes(b"fixture")
    config = load_settings(
        tmp_path / "missing.json", {"RQI_PATHS_DATA_DIR": str(tmp_path)}
    )
    monkeypatch.setattr(walk_forward, "settings", config)
    monkeypatch.setattr(walk_forward, "load_dataset", lambda path: (metadata, splits))
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "walk_forward",
            str(dataset),
            "--first-validation",
            "2025-03-01T00:01:00Z",
            "--window-minutes",
            "1",
            "--folds",
            "1",
        ],
    )
    walk_forward.main()
    (report,) = (tmp_path / "experiments").glob("walk_forward_*.json")
    payload = json.loads(report.read_text())
    assert payload["dataset_sha256"] == walk_forward.sha256_file(dataset)
    assert set(payload["model_settings"]) == set(walk_forward.MODEL_TRAINERS)
    assert all(row["training_rows"] == 55 for row in payload["results"])

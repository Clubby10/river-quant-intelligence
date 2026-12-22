import sys

import pytest

from ml import artifacts, dataset, predict, train
from tests.helpers.market import model_metadata, observations


def test_baseline_training_to_offline_prediction(tmp_path, monkeypatch, capsys):
    rows = observations(180)
    splits = {
        "train": rows.iloc[:90],
        "validation": rows.iloc[100:140],
        "test": rows.iloc[150:],
    }
    source = tmp_path / "sample"
    rows.to_csv(source)
    for module in (dataset, train, predict):
        monkeypatch.setattr(
            module,
            "load_dataset",
            lambda path: (model_metadata() | {"thresholdBps": 0.25}, splits),
        )
    monkeypatch.setattr(artifacts, "MODEL_DIRECTORY", tmp_path)
    monkeypatch.setattr(sys, "argv", ["dataset", str(source)])
    dataset.main()
    assert "training label counts" in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["train", str(source), "--save-model"])
    train.main()
    output = capsys.readouterr().out
    assert "Model: dummy" in output and "Model: logistic" in output
    model = tmp_path / "logistic_regression_v1.joblib"
    monkeypatch.setattr(
        sys, "argv", ["predict", str(model), str(source), "--rows", "2"]
    )
    predict.main()
    assert "Prediction rows: 2" in capsys.readouterr().out


def test_missing_dataset_rejected_before_loading_q(tmp_path):
    with pytest.raises(FileNotFoundError):
        dataset.load_dataset(tmp_path / "missing")

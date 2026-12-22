import numpy as np
import pandas as pd
import pytest

from ml.dataset import FEATURE_COLUMNS, make_xy, validate_chronology
from ml.evaluate import evaluate_classifier
from ml.train import MODEL_TRAINERS
from tests.helpers.market import observations


@pytest.mark.parametrize("name", MODEL_TRAINERS)
def test_training_and_evaluation_contract(name):
    rows = observations()
    X, y = make_xy(rows.iloc[:150])
    validation, expected = make_xy(rows.iloc[150:])
    validation += 1000
    model = MODEL_TRAINERS[name](X, y)
    scores = evaluate_classifier(model, validation, expected)
    assert list(model.classes_) == ["down", "unchanged", "up"]
    assert scores["confusion_matrix"].to_numpy().sum() == len(expected)
    assert 0 <= scores["accuracy"] <= 1
    assert 0 <= scores["macro_f1"] <= 1
    assert np.isfinite(scores["log_loss"])
    probs = model.predict_proba(validation)
    assert ((probs >= 0) & (probs <= 1)).all()
    np.testing.assert_allclose(probs.sum(axis=1), 1)
    if "logistic" in name:
        scaler = model.named_steps["scaler"]
        np.testing.assert_allclose(scaler.mean_, X.mean())
        assert scaler.n_samples_seen_ == len(X)


@pytest.mark.parametrize("name", MODEL_TRAINERS)
def test_missing_class_rejected(name):
    rows = observations()
    with pytest.raises(ValueError, match="missing classes"):
        MODEL_TRAINERS[name](*make_xy(rows[rows.label != "up"]))


def test_feature_order_and_invalid_inputs():
    frame = observations()
    X, _ = make_xy(frame.iloc[:, ::-1])
    assert list(X) == list(FEATURE_COLUMNS)
    for invalid in (
        frame.iloc[:0],
        frame.drop(columns="spreadBps"),
        frame.assign(spreadBps="bad"),
        frame.assign(spreadBps=np.inf),
        frame.assign(spreadBps=np.nan),
        frame.assign(label="other"),
    ):
        with pytest.raises(ValueError):
            make_xy(invalid)


@pytest.mark.parametrize("boundary", ["train", "validation"])
def test_labels_touching_next_split_are_rejected(boundary):
    rows = observations()
    splits = {
        "train": rows.iloc[:50].copy(),
        "validation": rows.iloc[55:105].copy(),
        "test": rows.iloc[110:].copy(),
    }
    validate_chronology(splits)
    prior = splits[boundary]
    prior.loc[prior.index[-1], "labelEnd"] += pd.Timedelta(seconds=1)
    with pytest.raises(ValueError, match="overlap"):
        validate_chronology(splits)


@pytest.mark.parametrize(
    "problem", ["empty", "unordered", "duplicate", "missing", "zero horizon"]
)
def test_bad_chronology(problem):
    rows = observations()
    invalid = {
        "empty": rows.iloc[:0],
        "unordered": rows.iloc[::-1],
        "duplicate": pd.concat([rows, rows.tail(1)]),
        "missing": rows.assign(labelEnd=pd.NaT),
        "zero horizon": rows.assign(labelEnd=rows.predictionTime),
    }
    with pytest.raises(ValueError, match="train"):
        validate_chronology({"train": invalid[problem]})


def test_training_imports_without_pykx():
    import subprocess
    import sys

    from config import ROOT

    subprocess.run(
        [
            sys.executable,
            "-c",
            """
import sys
sys.modules['pykx'] = None
from ml import dataset, train, walk_forward, predict
assert len(train.MODEL_TRAINERS) == 5
""",
        ],
        cwd=ROOT,
        check=True,
        timeout=20,
    )

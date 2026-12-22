import numpy as np
import pandas as pd
import pytest

pytestmark = pytest.mark.pykx
pytest.importorskip("pykx")

from ml.dataset import FEATURE_COLUMNS
from ml.evaluate import evaluate_classifier
from ml.train import train_random_forest


def sample_data():
    rng = np.random.default_rng(42)

    X = pd.DataFrame(
        rng.normal(size=(600, len(FEATURE_COLUMNS))),
        columns=FEATURE_COLUMNS,
    )

    y = pd.Series(
        np.where(
            abs(X.iloc[:, 0]) < 0.3,
            "unchanged",
            np.where(
                X.iloc[:, 0] * X.iloc[:, 1] > 0,
                "up",
                "down",
            ),
        )
    )

    return X, y


def test_forest_works_with_existing_evaluator():
    X, y = sample_data()

    model = train_random_forest(X.iloc[:450], y.iloc[:450])
    X_check = X.iloc[450:]
    y_check = y.iloc[450:]

    assert list(model.classes_) == ["down", "unchanged", "up"]

    probabilities = model.predict_proba(X_check)

    assert probabilities.shape == (150, 3)
    assert np.isfinite(probabilities).all()
    assert ((probabilities >= 0) & (probabilities <= 1)).all()
    np.testing.assert_allclose(probabilities.sum(axis=1), 1.0)

    scores = evaluate_classifier(model, X_check, y_check)

    assert scores["confusion_matrix"].to_numpy().sum() == 150


def test_forest_rejects_missing_training_classes():
    X, _ = sample_data()
    y = pd.Series(["down"] * len(X))

    with pytest.raises(ValueError, match="missing classes"):
        train_random_forest(X, y)
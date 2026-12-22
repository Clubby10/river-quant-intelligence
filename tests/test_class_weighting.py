import pytest
import numpy as np
import pandas as pd

pytestmark = pytest.mark.pykx
pytest.importorskip("pykx")

from ml.dataset import FEATURE_COLUMNS
from ml.train import (
    train_balanced_logistic_regression,
    train_logistic_regression,
)


def test_balancing_changes_class_influence():
    y = pd.Series(
        ["down"] * 12
        + ["unchanged"] * 3
        + ["up"] * 15
    )

    X = pd.DataFrame(
        0.0,
        index=range(len(y)),
        columns=FEATURE_COLUMNS,
    )

    ordinary = train_logistic_regression(X, y)
    balanced = train_balanced_logistic_regression(X, y)

    for model in (ordinary, balanced):
        assert list(model.classes_) == ["down", "unchanged", "up"]
        assert int(
            model.named_steps["scaler"].n_samples_seen_
        ) == len(X)

    np.testing.assert_allclose(
        ordinary.predict_proba(X.iloc[:1])[0],
        [0.4, 0.1, 0.5],
        atol=1e-3,
        rtol=0,
    )

    np.testing.assert_allclose(
        balanced.predict_proba(X.iloc[:1])[0],
        [1 / 3, 1 / 3, 1 / 3],
        atol=1e-3,
        rtol=0,
    )
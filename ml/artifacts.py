"""Save and reload verified experinmental model artifiacts"""

from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import os
from pathlib import Path
import platform
import re
from tempfile import TemporaryDirectory

import joblib
import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator

from config import settings

from .market_features import EXTENDED_COLUMNS
from .side_volume import SIDE_COLUMNS
from .dataset import FEATURE_COLUMNS, PROJECT_ROOT

MODEL_DIRECTORY = settings.paths.data_dir / "models"

def runtime_versions() -> dict[str, str]:
    packages = (
        "scikit-learn",
        "numpy",
        "scipy",
        "pandas",
        "joblib",
    )

    versions = {package: version(package) for package in packages}
    versions["python"] = platform.python_version()

    return versions

def load_artifact(path: str | Path) -> dict:
    artifact_path = Path(path).expanduser()

    if not artifact_path.is_absolute():
        artifact_path = PROJECT_ROOT / artifact_path

    artifact = joblib.load(artifact_path)

    if artifact["format_version"] != 1:
        raise ValueError("Unsipported model artifiact format")

    if artifact["versions"] != runtime_versions():
        raise ValueError("Model env differes from the current env")

    if tuple(artifact["feature_columns"]) not in (FEATURE_COLUMNS, FEATURE_COLUMNS + SIDE_COLUMNS, FEATURE_COLUMNS + EXTENDED_COLUMNS):
        raise ValueError("Saved features order does not match this application")

    model = artifact["model"]

    if list(model.feature_names_in_) != artifact["feature_columns"]:
        raise ValueError("Model feature names do not match artifact metadata")

    if list(model.classes_) != artifact["class_order"]:
        raise ValueError("Model classes do not math artifact metadata")

    return artifact

def save_artifact(
    model: BaseEstimator,
    dataset_path: str | Path,
    dataset_metadata: dict,
    validation_metrics: dict,
    X_check: pd.DataFrame,
    *,
    model_name: str = "logistic_regression",
) -> Path:
    """Save a fitted probability classifier under its own versioned name."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", model_name):
        raise ValueError("Use a model name containing letters, digits, underscores or hyphens, starting with a letter or digit")

    source = Path(dataset_path).expanduser()

    if not source.is_absolute():
        source = PROJECT_ROOT / source

    source = source.resolve()

    with source.open("rb") as stream:
        dataset_hash = hashlib.file_digest(stream, "sha256").hexdigest()

    artifact = {
        "format_version": 1,
        "status": "experimental",
        "model_name": model_name,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "model": model,
        "feature_columns": list(model.feature_names_in_),
        "class_order": list(model.classes_),
        "dataset_path": str(source),
        "dataset_sha256": dataset_hash,
        "dataset_metadata": dataset_metadata,
        "validation_metrics": validation_metrics,
        "versions": runtime_versions(),
    }

    MODEL_DIRECTORY.mkdir(parents=True, exist_ok=True)

    with TemporaryDirectory(prefix=".model-", dir=MODEL_DIRECTORY) as temporary:
        staged_path = Path(temporary) / "artifact.joblib"

        joblib.dump(artifact, staged_path, compress=3)

        restored = load_artifact(staged_path)
        restored_model = restored["model"]

        np.testing.assert_array_equal(model.predict(X_check), restored_model.predict(X_check))

        np.testing.assert_allclose(
            model.predict_proba(X_check),
            restored_model.predict_proba(X_check),
            # Parallel tree predictions can sum probabilities in a different order.
            rtol=0,
            atol=1e-14,
        )

        existing_versions = []

        prefix = f"{model_name}_v"
        for path in MODEL_DIRECTORY.glob(f"{prefix}*.joblib"):
            suffix = path.stem.removeprefix(prefix)

            if suffix.isdigit():
                existing_versions.append(int(suffix))

        next_version = max(existing_versions, default=0) + 1

        while True:
            output = MODEL_DIRECTORY / f"{prefix}{next_version}.joblib"

            try:
                os.link(staged_path, output)
                break
            except FileExistsError:
                next_version += 1

    return output

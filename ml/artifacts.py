"""Save and reload verified experinmental model artifiacts"""

from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import os
from pathlib import Path
import platform
from tempfile import TemporaryDirectory

import joblib
import numpy as np
import pandas as pd
from sklearn.pipeline import Pipeline

from .dataset import FEATURE_COLUMNS, PROJECT_ROOT

MODEL_DIRECTORY = PROJECT_ROOT / "data" / "models"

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

    if tuple(artifact["feature_columns"]) != FEATURE_COLUMNS:
        raise ValueError("Saved features order does not match this application")

    model = artifact["model"]

    if list(model.feature_names_in_) != artifact["feature_columns"]:
        raise ValueError("Model feature names do not match artifact metadata")

    if list(model.classes_) != artifact["class_order"]:
        raise ValueError("Model classes do not math artifact metadata")

    return artifact

def save_artifact(model: Pipeline, dataset_path: str | Path, dataset_metadata: dict, validation_metrics: dict, X_check: pd.DataFrame) -> Path:
    source = Path(dataset_path).expanduser()

    if not source.is_absolute():
        source = PROJECT_ROOT / source

    source = source.resolve()

    with source.open("rb") as stream:
        dataset_hash = hashlib.file_digest(stream, "sha256").hexdigest()

    artifact = {
        "format_version": 1,
        "status": "experimental",
        "model_name": "logistic_regression",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "model": model,
        "feature_columns": list(FEATURE_COLUMNS),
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
            rtol = 0,
            atol = 0,
        )

        existing_versions = []

        for path in MODEL_DIRECTORY.glob("logistic_regression_v*.joblib"):
            suffix = path.stem.removeprefix("logistic_regression_v")

            if suffix.isdigit():
                existing_versions.append(int(suffix))

        next_version = max(existing_versions, default=0) + 1

        while True:
            output = (MODEL_DIRECTORY / f"logistic_regression_v{next_version}.joblib")

            try:
                os.link(staged_path, output)
                break
            except FileExistsError:
                next_version += 1

    return output
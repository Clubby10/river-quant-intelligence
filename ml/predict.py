"""Run a saved model on features rows without retraining"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from .artifacts import load_artifact
from .dataset import load_dataset

class MarketPredictor:
    def __init__(self, artifact_path: str | Path) -> None:
        artifact = load_artifact(artifact_path)

        self.model = artifact["model"]
        self.feature_columns = list(artifact["feature_columns"])
        self.class_order = list(artifact["class_order"])

        self.symbol = artifact["dataset_metadata"]["symbol"]
        self.horizon = artifact["dataset_metadata"]["horizon"]
        self.max_quote_age = artifact["dataset_metadata"]["maxQuoteAge"]

        self.model_version = Path(artifact_path).stem
        self.model_status = artifact["status"]

    def _prepare_features(self, rows: pd.DataFrame) -> pd.DataFrame:
        if rows.empty:
            raise ValueError("No feature rows supplied")

        if not rows.columns.is_unique:
            raise ValueError("Input contains duplicate column names")

        required = {"sym", "predictionTime", *self.feature_columns}
        missing = required - set(rows.columns)

        if missing:
            raise ValueError(f"Missing prediction columns: {sorted(missing)}")

        if not rows["sym"].eq(self.symbol).fillna(False).all():
            raise ValueError(f"This model expect symbol {self.symbol}")

        times = rows["predictionTime"]

        if not pd.api.types.is_datetime64_any_dtype(times.dtype):
            raise ValueError("predictionTime must contain pandas datetimes")

        if times.isna().any():
            raise ValueError("predictionTime contains missing timestamps")

        if rows.duplicated(["sym", "predictionTime"]).any():
            raise ValueError("Duplicate prediction rows in this batch")

        if "featuresReady" in rows.columns:
            readiness = rows["featuresReady"]

            if not pd.api.types.is_bool_dtype(readiness.dtype):
                raise ValueError("featuresReady must be Boolean")

            if not readiness.fillna(False).all():
                raise ValueError("Batch contains features that are not ready")

        X = rows.loc[:, self.feature_columns].copy()

        if not all(pd.api.types.is_numeric_dtype(dtype) for dtype in X.dtypes):
            raise ValueError("All model features must be numeric")

        if not np.isfinite(X.to_numpy(dtype=float)).all():
            raise ValueError("Model features contain missing or infinite values")

        return X

    def predict(self, rows: pd.DataFrame) -> pd.DataFrame:
        X = self._prepare_features(rows)

        predicted_classes = self.model.predict(X)
        probabilities = self.model.predict_proba(X)

        result = rows.loc[:, ["sym", "predictionTime"]].copy()
        result = result.reset_index(drop=True)

        result["predictionTime"] = pd.to_datetime(result["predictionTime"], utc=True)

        result["horizonEnd"] = result["predictionTime"] + self.horizon
        result["generatedAt"] = pd.Timestamp.now(tz="UTC")

        result["modelVersion"] = self.model_version
        result["modelStatus"] = self.model_status
        result["predictedClass"] = predicted_classes

        for index, label in enumerate(self.class_order):
            result[f"prob_{label}"] = probabilities[:, index]

        return result

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--rows", type=int, default=5)
    args = parser.parse_args()

    if args.rows <= 0:
        parser.error("--rows must be positive")

    predictor = MarketPredictor(args.model)
    _, splits = load_dataset(args.dataset)

    input_columns = ["sym", "predictionTime", *predictor.feature_columns,]
    rows = (splits["validation"].loc[:, input_columns].head(args.rows).copy())

    predictions = predictor.predict(rows)

    print(f"Model: {predictor.model_version}")
    print(f"Status: {predictor.model_status}")
    print(f"Prediction rows: {len(predictions)}")
    print(predictions.to_string(index=False, float_format=lambda value: f"{value:.4f}",))

if __name__ == "__main__":
    main()
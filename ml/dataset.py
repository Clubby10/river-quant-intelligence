"""Load saved q datasets and prepare inputs for classification."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]

FEATURE_COLUMNS = (
    "spreadBps",
    "bookImbalance",
    "momentum60sBps",
    "volatility60sBps",
    "volume60s",
    "tradeIntensity60s",
)

SPLIT_NAMES = ("train", "validation", "test")
LABELS = {"down", "unchanged", "up"}

def load_dataset(path: str | Path) -> tuple[dict, dict[str, pd.DataFrame]]:
    dataset_path = Path(path).expanduser()

    if not dataset_path.is_absolute():
        dataset_path = PROJECT_ROOT / dataset_path

    dataset_path = dataset_path.resolve()

    if not dataset_path.is_file():
        raise FileNotFoundError(f"Dataset not found: {dataset_path}")

    # Offline training and evaluation on DataFrames need no q runtime.
    import pykx as kx

    bundle = kx.q("{get hsym x}", kx.SymbolAtom(str(dataset_path)),)

    metadata = bundle["metadata"].py()

    if metadata["version"] != 1:
        raise ValueError("Unsipported dataset format version")

    if tuple(metadata["featureColumns"]) != FEATURE_COLUMNS:
        raise ValueError("Dataset features do not match the expected model inputs")

    splits = {name: bundle["splits"][name].pd() for name in SPLIT_NAMES}

    return metadata, splits

def make_xy(frame: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    if frame.empty:
        raise ValueError("Cannont prepare an empty split")

    required = set(FEATURE_COLUMNS) | {"label"}
    missing = required - set(frame.columns)

    if missing:
        raise ValueError(f"Missing dataset columns: {sorted(missing)}")

    X = frame.loc[:, list(FEATURE_COLUMNS)].copy()
    y = frame.loc[:, "label"].copy()

    if not all(pd.api.types.is_numeric_dtype(dtype) for dtype in X.dtypes):
        raise ValueError("All feature columns must be numeric")

    if not np.isfinite(X.to_numpy(dtype=float)).all():
        raise ValueError("Feature values contain missing or infinite numbers")

    if not y.isin(LABELS).all():
        raise ValueError("Labels must be down, unchanged, or up")

    return X, y

def validate_chronology(splits: dict[str, pd.DataFrame]) -> None:
    for name in SPLIT_NAMES:
        frame = splits[name]

        if frame.empty:
            raise ValueError(f"{name}: split is empty")

        times = frame["predictionTime"]
        label_ends = frame["labelEnd"]

        if times.isna().any() or label_ends.isna().any():
            raise ValueError(f"{name}: missing timestamps")

        if not times.is_monotonic_increasing or times.duplicated().any():
            raise ValueError(f"{name}: prediction times must strictly increase")

        if not (label_ends > times).all():
            raise ValueError(f"{name}: labels must end after prediction time")

    for earlier, later in (("train", "validation"), ("validation", "test")):
        latest_label_end = splits[earlier]["labelEnd"].max()
        earliest_prediction = splits[later]["predictionTime"].min()

        if latest_label_end >= earliest_prediction:
            raise ValueError(f"{earlier} labels overlap {later} observations")

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    args = parser.parse_args()

    metadata, splits = load_dataset(args.dataset)
    validate_chronology(splits)

    print(f"Symbol: {metadata['symbol']}")
    print(f"Prediction horizon: {metadata['horizon']}")
    print(f"Label threshold: {metadata['thresholdBps']} bps")
    print(f"Features: {list(FEATURE_COLUMNS)}")

    for name in SPLIT_NAMES:
        X, y = make_xy(splits[name])
        print(f"{name}: X={X.shape}, y={y.shape}")

        if name == "train":
            print("training label counts:")
            print(y.value_counts().sort_index().to_string())

if __name__ == "__main__":
    main()

"""Evaluate chronological folds inside a dataset's training split."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from uuid import uuid4

import pandas as pd

from .artifacts import runtime_versions
from .dataset import (
    FEATURE_COLUMNS,
    LABELS,
    PROJECT_ROOT,
    load_dataset,
    make_xy,
    validate_chronology,
)
from .evaluate import evaluate_classifier
from .train import train_dummy, train_logistic_regression, train_balanced_logistic_regression, train_random_forest


def sha256_file(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()

def build_folds(
    frame: pd.DataFrame,
    first_validation: pd.Timestamp,
    window: pd.Timedelta,
    fold_count: int,
    development_end: pd.Timestamp,
) -> list:
    if fold_count < 1 or window <= pd.Timedelta(0):
        raise ValueError("Fold count and window must be positive")

    if first_validation + fold_count * window > development_end:
        raise ValueError("Folds must stay inside the original training period")

    folds = []

    for number in range(1, fold_count + 1):
        start = first_validation + (number - 1) * window
        end = start + window

        train = frame.loc[
            (frame["predictionTime"] < start)
            & (frame["labelEnd"] < start)
        ].copy()

        validation = frame.loc[
            (frame["predictionTime"] >= start)
            & (frame["predictionTime"] < end)
            & (frame["labelEnd"] < end)
        ].copy()

        if train.empty or validation.empty:
            raise ValueError(f"Fold {number} has an empty split")

        if train["labelEnd"].max() >= validation["predictionTime"].min():
            raise ValueError(f"Fold {number} has overlapping label windows")

        folds.append((number, start, end, train, validation))

    return folds

def evaluate_folds(folds: list) -> tuple[list[dict], dict]:
    records = []
    settings = {}

    for number, start, end, train, validation in folds:
        X_train, y_train = make_xy(train)
        X_validation, y_validation = make_xy(validation)

        models = {
            "dummy": train_dummy(X_train, y_train),
            "logistic": train_logistic_regression(X_train, y_train),
        }

        scaler = models["logistic"].named_steps["scaler"]

        if int(scaler.n_samples_seen_) != len(X_train):
            raise ValueError("Scaler training-row count does not match")

        settings = {
            "dummy": models["dummy"].get_params(),
            "scaler": scaler.get_params(),
            "logistic": models["logistic"]
            .named_steps["classifier"]
            .get_params(),
        }

        for name, model in models.items():
            scores = evaluate_classifier(
                model, X_validation, y_validation
            )

            counts = pd.Series(
                model.predict(X_validation)
            ).value_counts()

            records.append({
                "fold": number,
                "model": name,
                "validation_start": start.isoformat(),
                "validation_end": end.isoformat(),
                "training_rows": len(train),
                "validation_rows": len(validation),
                "accuracy": scores["accuracy"],
                "macro_f1": scores["macro_f1"],
                "log_loss": scores["log_loss"],
                "pred_down": int(counts.get("down", 0)),
                "pred_unchanged": int(counts.get("unchanged", 0)),
                "pred_up": int(counts.get("up", 0)),
                "confusion_matrix": scores["confusion_matrix"]
                .to_numpy()
                .tolist(),
            })

        print(
            f"Completed fold {number}: "
            f"{len(train)} training, {len(validation)} evaluation rows"
        )

    return records, settings

def compare_class_weights(dataset_path: str, first_validation: str, window_minutes: int = 60, fold_count: int = 3) -> Path:
    source = Path(dataset_path).expanduser()

    if not source.is_absolute():
        source = PROJECT_ROOT / source

    source = source.resolve()
    dataset_hash = sha256_file(source)

    metadata, splits = load_dataset(source)
    validate_chronology(splits)

    development = splits["train"].copy()

    for column in ("predictionTime", "labelEnd"):
        development[column] = pd.to_datetime(
            development[column], utc=True
        )

    first = pd.Timestamp(first_validation)

    if pd.isna(first) or first.tzinfo is None:
        raise ValueError("First validation time must include a timezone")

    first = first.tz_convert("UTC")

    folds = build_folds(
        development,
        first,
        pd.Timedelta(minutes=window_minutes),
        fold_count,
        pd.to_datetime(metadata["bounds"][1], utc=True),
    )

    # Reuse the existing dummy and ordinary logistic evaluations.
    records, settings = evaluate_folds(folds)

    # Add the balanced candidate on exactly the same folds.
    for number, start, end, train, validation in folds:
        X_train, y_train = make_xy(train)
        X_validation, y_validation = make_xy(validation)

        model = train_balanced_logistic_regression(
            X_train, y_train
        )

        scaler = model.named_steps["scaler"]

        if int(scaler.n_samples_seen_) != len(X_train):
            raise ValueError("Balanced scaler training-row count mismatch")

        settings["logistic_balanced"] = {
            "scaler": scaler.get_params(),
            "classifier": model.named_steps["classifier"].get_params(),
        }

        scores = evaluate_classifier(
            model, X_validation, y_validation
        )

        counts = pd.Series(
            model.predict(X_validation)
        ).value_counts()

        training_counts = y_train.value_counts()

        records.append({
            "fold": number,
            "model": "logistic_balanced",
            "validation_start": start.isoformat(),
            "validation_end": end.isoformat(),
            "training_rows": len(train),
            "validation_rows": len(validation),
            "class_weights": {
                label: len(y_train) / (
                    len(LABELS) * int(training_counts[label])
                )
                for label in sorted(LABELS)
            },
            "accuracy": scores["accuracy"],
            "macro_f1": scores["macro_f1"],
            "log_loss": scores["log_loss"],
            "pred_down": int(counts.get("down", 0)),
            "pred_unchanged": int(counts.get("unchanged", 0)),
            "pred_up": int(counts.get("up", 0)),
            "confusion_matrix": scores["confusion_matrix"]
            .to_numpy()
            .tolist(),
        })

        print(f"Completed balanced candidate for fold {number}")

    # Derive unchanged-class metrics for every candidate.
    unchanged_index = sorted(LABELS).index("unchanged")

    for record in records:
        matrix = record["confusion_matrix"]
        correct = matrix[unchanged_index][unchanged_index]
        actual = sum(matrix[unchanged_index])
        predicted = sum(row[unchanged_index] for row in matrix)

        precision = correct / predicted if predicted else 0.0
        recall = correct / actual if actual else 0.0

        record["unchanged_precision"] = precision
        record["unchanged_recall"] = recall
        record["unchanged_f1"] = (
            2 * precision * recall / (precision + recall)
            if precision + recall
            else 0.0
        )

    if sha256_file(source) != dataset_hash:
        raise RuntimeError("Dataset changed during evaluation")

    report = {
        "format_version": 1,
        "experiment": "class_weight_comparison",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "dataset_path": str(source),
        "dataset_sha256": dataset_hash,
        "source_sha256": {
            name: sha256_file(PROJECT_ROOT / "ml" / name)
            for name in (
                "train.py",
                "walk_forward.py",
                "dataset.py",
                "evaluate.py",
                "artifacts.py",
            )
        },
        "versions": runtime_versions(),
        "scope": "internal folds within original training split",
        "primary_metric": "macro_f1",
        "feature_columns": list(FEATURE_COLUMNS),
        "class_order": sorted(LABELS),
        "first_validation": first.isoformat(),
        "window_minutes": window_minutes,
        "fold_count": fold_count,
        "model_settings": settings,
        "results": records,
    }

    directory = PROJECT_ROOT / "data" / "experiments"
    directory.mkdir(parents=True, exist_ok=True)

    output = directory / f"class_weights_{uuid4().hex}.json"
    serialized = json.dumps(report, indent=2, allow_nan=False)

    with output.open("x") as stream:
        stream.write(serialized + "\n")

    table = pd.DataFrame(records)

    metrics = [
        "accuracy",
        "macro_f1",
        "log_loss",
        "unchanged_precision",
        "unchanged_recall",
        "unchanged_f1",
    ]
    counts = ["pred_down", "pred_unchanged", "pred_up"]

    print("\nResults by fold:")
    print(
        table.set_index(["fold", "model"])
        .sort_index()[metrics + counts]
        .to_string(float_format=lambda value: f"{value:.4f}")
    )

    print("\nMean scores across folds:")
    print(
        table.groupby("model")[metrics]
        .mean()
        .to_string(float_format=lambda value: f"{value:.4f}")
    )

    print(f"\nSaved comparison: {output}")
    print("Outer validation and test performance were not evaluated.")

    return output

def compare_random_forest(
    dataset_path: str,
    first_validation: str,
    window_minutes: int = 60,
    fold_count: int = 3,
) -> Path:
    source = Path(dataset_path).expanduser()

    if not source.is_absolute():
        source = PROJECT_ROOT / source

    source = source.resolve()
    dataset_hash = sha256_file(source)

    metadata, splits = load_dataset(source)
    validate_chronology(splits)

    development = splits["train"].copy()

    for column in ("predictionTime", "labelEnd"):
        development[column] = pd.to_datetime(
            development[column], utc=True
        )

    first = pd.Timestamp(first_validation)

    if pd.isna(first) or first.tzinfo is None:
        raise ValueError("First validation time must include a timezone")

    first = first.tz_convert("UTC")

    folds = build_folds(
        development,
        first,
        pd.Timedelta(minutes=window_minutes),
        fold_count,
        pd.to_datetime(metadata["bounds"][1], utc=True),
    )

    trainers = {
        "dummy": train_dummy,
        "logistic": train_logistic_regression,
        "logistic_balanced": train_balanced_logistic_regression,
        "random_forest": train_random_forest,
    }

    records = []
    settings = {}
    unchanged_index = sorted(LABELS).index("unchanged")

    for number, start, end, train, validation in folds:
        X_train, y_train = make_xy(train)
        X_validation, y_validation = make_xy(validation)

        for name, trainer in trainers.items():
            model = trainer(X_train, y_train)

            if name in ("logistic", "logistic_balanced"):
                scaler = model.named_steps["scaler"]

                if int(scaler.n_samples_seen_) != len(X_train):
                    raise ValueError(
                        f"{name}: scaler training-row count mismatch"
                    )

                settings[name] = {
                    step: estimator.get_params()
                    for step, estimator in model.named_steps.items()
                }
            else:
                settings[name] = model.get_params()

            scores = evaluate_classifier(
                model, X_validation, y_validation
            )

            counts = pd.Series(
                model.predict(X_validation)
            ).value_counts()

            matrix = scores["confusion_matrix"].to_numpy()
            correct = int(matrix[unchanged_index, unchanged_index])
            actual = int(matrix[unchanged_index, :].sum())
            predicted = int(matrix[:, unchanged_index].sum())

            precision = correct / predicted if predicted else 0.0
            recall = correct / actual if actual else 0.0
            unchanged_f1 = (
                2 * precision * recall / (precision + recall)
                if precision + recall
                else 0.0
            )

            records.append({
                "fold": number,
                "model": name,
                "validation_start": start.isoformat(),
                "validation_end": end.isoformat(),
                "training_rows": len(train),
                "validation_rows": len(validation),
                "training_class_counts": {
                    label: int((y_train == label).sum())
                    for label in sorted(LABELS)
                },
                "accuracy": scores["accuracy"],
                "macro_f1": scores["macro_f1"],
                "log_loss": scores["log_loss"],
                "unchanged_precision": precision,
                "unchanged_recall": recall,
                "unchanged_f1": unchanged_f1,
                "pred_down": int(counts.get("down", 0)),
                "pred_unchanged": int(counts.get("unchanged", 0)),
                "pred_up": int(counts.get("up", 0)),
                "confusion_matrix": matrix.tolist(),
            })

        print(
            f"Completed fold {number}: "
            f"{len(train)} training, "
            f"{len(validation)} evaluation rows"
        )

    if sha256_file(source) != dataset_hash:
        raise RuntimeError("Dataset changed during evaluation")

    report = {
        "format_version": 1,
        "experiment": "random_forest_comparison",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "dataset_path": str(source),
        "dataset_sha256": dataset_hash,
        "source_sha256": {
            name: sha256_file(PROJECT_ROOT / "ml" / name)
            for name in (
                "train.py",
                "walk_forward.py",
                "dataset.py",
                "evaluate.py",
                "artifacts.py",
            )
        },
        "versions": runtime_versions(),
        "scope": "internal folds within original training split",
        "primary_metric": "macro_f1",
        "feature_columns": list(FEATURE_COLUMNS),
        "class_order": sorted(LABELS),
        "first_validation": first.isoformat(),
        "window_minutes": window_minutes,
        "fold_count": fold_count,
        "model_settings": settings,
        "results": records,
    }

    directory = PROJECT_ROOT / "data" / "experiments"
    directory.mkdir(parents=True, exist_ok=True)

    output = directory / f"random_forest_{uuid4().hex}.json"
    serialized = json.dumps(report, indent=2, allow_nan=False)

    with output.open("x") as stream:
        stream.write(serialized + "\n")

    table = pd.DataFrame(records)

    metrics = [
        "accuracy",
        "macro_f1",
        "log_loss",
        "unchanged_precision",
        "unchanged_recall",
        "unchanged_f1",
    ]
    counts = ["pred_down", "pred_unchanged", "pred_up"]

    print("\nResults by fold:")
    print(
        table.set_index(["fold", "model"])
        .sort_index()[metrics + counts]
        .to_string(float_format=lambda value: f"{value:.4f}")
    )

    print("\nMean scores across folds:")
    print(
        table.groupby("model")[metrics]
        .mean()
        .to_string(float_format=lambda value: f"{value:.4f}")
    )

    print(f"\nSaved comparison: {output}")
    print("Outer validation and test performance were not evaluated.")

    return output

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--first-validation", required=True)
    parser.add_argument("--window-minutes", type=int, default=10)
    parser.add_argument("--folds", type=int, default=3)
    args = parser.parse_args()

    first_validation = pd.Timestamp(args.first_validation)

    if pd.isna(first_validation) or first_validation.tzinfo is None:
        parser.error("--first-validation must include a timezone")

    first_validation = first_validation.tz_convert("UTC")

    source = args.dataset.expanduser()
    if not source.is_absolute():
        source = PROJECT_ROOT / source
    source = source.resolve()

    dataset_hash = sha256_file(source)

    source_files = (
        "walk_forward.py",
        "dataset.py",
        "train.py",
        "evaluate.py",
        "artifacts.py",
    )
    source_hashes = {
        name: sha256_file(PROJECT_ROOT / "ml" / name)
        for name in source_files
    }

    metadata, splits = load_dataset(source)
    validate_chronology(splits)

    development = splits["train"].copy()

    for column in ("predictionTime", "labelEnd"):
        development[column] = pd.to_datetime(
            development[column], utc=True
        )

    development_end = pd.to_datetime(
        metadata["bounds"][1], utc=True
    )

    folds = build_folds(
        development,
        first_validation,
        pd.Timedelta(minutes=args.window_minutes),
        args.folds,
        development_end,
    )

    records, settings = evaluate_folds(folds)

    if sha256_file(source) != dataset_hash:
        raise RuntimeError("Dataset changed during evaluation")

    report = {
        "format_version": 1,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "development",
        "dataset_path": str(source),
        "dataset_sha256": dataset_hash,
        "source_sha256": source_hashes,
        "versions": runtime_versions(),
        "scope": "internal folds within original training split",
        "primary_metric": "macro_f1",
        "feature_columns": list(FEATURE_COLUMNS),
        "class_order": sorted(LABELS),
        "first_validation": first_validation.isoformat(),
        "window_minutes": args.window_minutes,
        "fold_count": args.folds,
        "model_settings": settings,
        "results": records,
    }

    directory = PROJECT_ROOT / "data" / "experiments"
    directory.mkdir(parents=True, exist_ok=True)

    output = directory / f"walk_forward_{uuid4().hex}.json"
    serialized = json.dumps(report, indent=2, allow_nan=False)

    with output.open("x") as stream:
        stream.write(serialized + "\n")

    table = pd.DataFrame(records)
    metrics = ["accuracy", "macro_f1", "log_loss"]
    counts = ["pred_down", "pred_unchanged", "pred_up"]

    print("\nResults by fold:")
    print(
        table.set_index(["fold", "model"])[metrics + counts]
        .to_string(float_format=lambda value: f"{value:.4f}")
    )

    print("\nMean scores across folds:")
    print(
        table.groupby("model")[metrics]
        .mean()
        .to_string(float_format=lambda value: f"{value:.4f}")
    )

    print(f"\nSaved experiment: {output}")
    print("Outer validation and test performance were not evaluated.")


if __name__ == "__main__":
    main()
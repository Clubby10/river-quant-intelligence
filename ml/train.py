"""Compare dummy and logisitic regression models on validation data"""

import argparse
from pathlib import Path
import warnings

import pandas as pd
from sklearn.dummy import DummyClassifier
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.ensemble import RandomForestClassifier, HistGradientBoostingClassifier

from .dataset import LABELS, load_dataset, make_xy, validate_chronology
from .evaluate import evaluate_classifier
from .artifacts import save_artifact

def train_dummy(X_train: pd.DataFrame, y_train: pd.Series,) -> DummyClassifier:
    missing_classes = LABELS - set(y_train)

    if missing_classes:
        raise ValueError(f"Training data is missing classes: {sorted(missing_classes)}")

    model = DummyClassifier(strategy="prior")
    model.fit(X_train, y_train)

    return model

def train_logistic_regression(X_train: pd.DataFrame, y_train: pd.Series) -> Pipeline:
    missing_classes = LABELS - set(y_train)

    if missing_classes:
        raise ValueError(f"Training data is missing classes: {sorted(missing_classes)}")

    model = Pipeline(steps=[
        ("scaler", StandardScaler()),
        ("classifier", LogisticRegression(max_iter=1000)),
    ])

    with warnings.catch_warnings():
        warnings.simplefilter("error", ConvergenceWarning)
        model.fit(X_train, y_train)

    return model

def train_balanced_logistic_regression(X_train: pd.DataFrame, y_train: pd.Series,) -> Pipeline:
    missing_classes = LABELS - set(y_train)

    if missing_classes:
        raise ValueError(f"Training data is missing classes: {sorted(missing_classes)}")

    model = Pipeline(steps=[
        ("scaler", StandardScaler()),
        ( "classifier",
         LogisticRegression(
             C=1.0, class_weight="balanced", max_iter=1000,
         ),),
    ])

    with warnings.catch_warnings():
        warnings.simplefilter("error", ConvergenceWarning)
        model.fit(X_train, y_train)

    return model

def train_random_forest(X_train: pd.DataFrame, y_train: pd.Series) -> RandomForestClassifier:
    missing_classes = LABELS - set(y_train)

    if missing_classes:
        raise ValueError(f"Training data is missing classes: {sorted(missing_classes)}")

    model = RandomForestClassifier(
        n_estimators=100,
        max_depth=5,
        min_samples_leaf=50,
        max_features="sqrt",
        bootstrap=True,
        class_weight=None,
        random_state=42,
        n_jobs=2,
    )

    model.fit(X_train, y_train)

    return model

def train_gradient_boosting(X_train: pd.DataFrame, y_train: pd.Series) -> HistGradientBoostingClassifier:
    missing_classes = LABELS - set(y_train)

    if missing_classes:
        raise ValueError(f"Training data is missing classes: {sorted(missing_classes)}")

    model = HistGradientBoostingClassifier(
        early_stopping=False,
        random_state=42,
    )

    model.fit(X_train, y_train)

    return model

def print_evaluation(name: str, results: dict) -> None:
    print(f"\nModel: {name}")

    print(f"Accuracy: {results['accuracy']:.4f}")
    print(f"Macro F1: {results['macro_f1']:.4f}")
    print(f"Log loss: {results['log_loss']:.4f}")

    print("\nClassification report:")
    print(results["classification_report"])

    print("Confusion matrix — rows=actual, columns=predicted:")
    print(results["confusion_matrix"].to_string())

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--save-model", action="store_true", help="Save and verify the experimental logistic-regression pipeline",)
    args = parser.parse_args()

    metadata, splits = load_dataset(args.dataset)
    validate_chronology(splits)

    X_train, y_train = make_xy(splits["train"])
    X_validation, y_validation = make_xy(splits["validation"])

    models = {
        "dummy" : train_dummy(X_train, y_train),
        "logistic_regression": train_logistic_regression(X_train, y_train),
    }

    print(f"Dataset: {args.dataset}")
    print(f"Symbol: {metadata['symbol']}")
    print(f"Training rows: {len(X_train)}")
    print(f"Validation rows: {len(X_validation)}")

    comparison_rows = []

    for name, model in models.items():
        results = evaluate_classifier(model, X_validation, y_validation,)

        print_evaluation(name, results)

        comparison_rows.append(
            {
                "model": name,
                "accuracy": results["accuracy"],
                "macro_f1": results["macro_f1"],
                "log_loss": results["log_loss"],
            }
        )

    comparison = pd.DataFrame(comparison_rows).set_index("model")

    print("\nValidation comparison:")
    print(comparison.to_string(float_format=lambda value: f"{value:.4f}"))

    scaler = models["logistic_regression"].named_steps["scaler"]

    print(f"\nRows used to fit the scaler: {int(scaler.n_samples_seen_)}")

    if args.save_model:
        output = save_artifact(
            model=models["logistic_regression"],
            dataset_path=args.dataset,
            dataset_metadata=metadata,
            validation_metrics=comparison.to_dict(orient="index"),
            X_check=X_validation,
        )
        print("\nReload verification passed.")
        print(f"Saved experimental model: {output}")

if __name__ == "__main__":
    main()
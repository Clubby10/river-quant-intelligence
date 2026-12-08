"""Train, evaluate, and optionally save a market-direction classifier."""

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
from .market_features import EXTENDED_COLUMNS, add_market_features
from .side_volume import SIDE_COLUMNS, add_side_volumes, read_trades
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

MODEL_TRAINERS = {
    "dummy": train_dummy,
    "logistic": train_logistic_regression,
    "balanced_logistic": train_balanced_logistic_regression,
    "random_forest": train_random_forest,
    "gradient_boosting": train_gradient_boosting,
}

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
    parser.add_argument(
        "--model",
        choices=MODEL_TRAINERS,
        help="Train the named model from the walk-forward comparison",
    )
    parser.add_argument(
        "--save-model",
        action="store_true",
        help="Save the fitted model and verify it reloads",
    )
    parser.add_argument("--side-volumes", action="store_true",
                        help="Include 10s and 60s buy and sell volumes for logistic regression")
    parser.add_argument("--market-features", action="store_true",
                        help="Include side volumes, trade imbalance, microprice, VWAP and short windows")
    args = parser.parse_args()
    if args.side_volumes and args.model not in (None, "logistic", "balanced_logistic"):
        parser.error("--side-volumes requires logistic or balanced_logistic")

    metadata, splits = load_dataset(args.dataset)
    validate_chronology(splits)

    X_train, y_train = make_xy(splits["train"])
    X_validation, y_validation = make_xy(splits["validation"])

    if args.side_volumes or args.market_features:
        trades = read_trades()
        for name, features in (("train", X_train), ("validation", X_validation)):
            if args.market_features:
                enriched = add_market_features(splits[name], trades, metadata["maxQuoteAge"])
            else:
                enriched = add_side_volumes(splits[name], trades)
            for column in (EXTENDED_COLUMNS if args.market_features else SIDE_COLUMNS):
                features[column] = enriched[column].to_numpy()
        metadata = dict(metadata, featureColumns=list(X_train.columns))

    names = [args.model] if args.model else ["dummy", "logistic"]
    selected_name = args.model or "logistic"
    models = {}
    metrics = {}

    print(f"Dataset: {args.dataset}")
    print(f"Symbol: {metadata['symbol']}")
    print(f"Training rows: {len(X_train)}")
    print(f"Validation rows: {len(X_validation)}")

    for name in names:
        model = MODEL_TRAINERS[name](X_train, y_train)
        results = evaluate_classifier(model, X_validation, y_validation)
        print_evaluation(name, results)

        models[name] = model
        metrics[name] = {
            "accuracy": float(results["accuracy"]),
            "macro_f1": float(results["macro_f1"]),
            "log_loss": float(results["log_loss"]),
        }

    print("\nValidation comparison:")
    print(pd.DataFrame.from_dict(metrics, orient="index").to_string())

    if args.save_model:
        # Preserve the existing logistic_regression_vN artifact sequence.
        artifact_name = (
            "logistic_regression" if selected_name == "logistic"
            else selected_name
        )
        output = save_artifact(
            model=models[selected_name],
            model_name=artifact_name,
            dataset_path=args.dataset,
            dataset_metadata=metadata,
            validation_metrics=metrics,
            X_check=X_validation,
        )
        print(f"\nSaved and verified: {output}")

if __name__ == "__main__":
    main()

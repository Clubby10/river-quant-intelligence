"""Train a dummy baseline and evaluate it on chronological validation data"""

import argparse
from pathlib import Path

import pandas as pd
from sklearn.dummy import DummyClassifier
from .dataset import LABELS, load_dataset, make_xy, validate_chronology
from .evaluate import evaluate_classifier

def train_dummy(X_train: pd.DataFrame, y_train: pd.Series,) -> DummyClassifier:
    missing_classes = LABELS - set(y_train)

    if missing_classes:
        raise ValueError(f"Training data is missing classes: {sorted(missing_classes)}")

    model = DummyClassifier(strategy="prior")
    model.fit(X_train, y_train)

    return model

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    args = parser.parse_args()

    metadata, splits = load_dataset(args.dataset)
    validate_chronology(splits)

    X_train, y_train = make_xy(splits["train"])
    X_validation, y_validation = make_xy(splits["validation"])

    model = train_dummy(X_train, y_train)

    results = evaluate_classifier(model, X_validation, y_validation)

    print(f"Dataset: {args.dataset}")
    print(f"Symbol: {metadata['symbol']}")
    print("Model: DummyClassifier(strategy='prior')")
    print(f"Training rows: {len(X_train)}")
    print(f"Validation rows: {len(X_validation)}")

    print("\nLearned training class probabilities:")
    for label, probability in zip(model.classes_, model.class_prior_):
        print(f"  {label}: {probability:.4f}")

    print("\nValidation metrics:")
    print(f"Accuracy: {results['accuracy']:.4f}")
    print(f"Macro F1: {results['macro_f1']:.4f}")
    print(f"Log loss: {results['log_loss']:.4f}")

    print("\nClassification report:")
    print(results["classification_report"])

    print("Confusion matrix — rows=actual, columns=predicted:")
    print(results["confusion_matrix"].to_string())

if __name__ == "__main__":
    main()
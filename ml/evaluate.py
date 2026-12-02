"""Evaluate classifiers using a consistent three class report"""

import pandas as pd
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score, log_loss
from .dataset import LABELS

CLASS_ORDER = sorted(LABELS)

def evaluate_classifier(model, X: pd.DataFrame, y: pd.Series,) -> dict:
    if list(model.classes_) != CLASS_ORDER:
        raise ValueError("Expected a fitted classifier with down, unchanged, and up classes")

    predictions = model.predict(X)
    probabilities = model.predict_proba(X)

    matrix = confusion_matrix(y, predictions, labels=CLASS_ORDER)

    return {
        "accuracy": accuracy_score(y, predictions),
        "macro_f1": f1_score(
            y,
            predictions,
            labels=CLASS_ORDER,
            average="macro",
            zero_division=0,
        ),
        "log_loss": log_loss(
            y,
            probabilities,
            labels=CLASS_ORDER,
        ),
        "classification_report": classification_report(
            y,
            predictions,
            labels=CLASS_ORDER,
            digits=4,
            zero_division=0,
        ),
        "confusion_matrix": pd.DataFrame(
            matrix,
            index=pd.Index(CLASS_ORDER, name="actual"),
            columns=pd.Index(CLASS_ORDER, name="predicted"),
        ),
    }
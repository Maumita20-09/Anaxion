"""
Model retraining engine.
Reads seed data + user feedback, retrains scikit-learn model,
saves updated model.pkl, and returns metrics.
"""
import os
import json
import pickle
from typing import Dict

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import SGDClassifier
from sklearn.pipeline import Pipeline
from sklearn.model_selection import cross_val_score, StratifiedKFold
from sklearn.metrics import (
    accuracy_score, precision_score, recall_score, f1_score,
    classification_report,
)
import numpy as np

from config import SEED_FILE, FEEDBACK_FILE, MODEL_FILE


def _load_all_data():
    """Load seed + feedback data, return (texts, labels)."""
    texts, labels = [], []

    # Seed data
    if os.path.exists(SEED_FILE):
        with open(SEED_FILE, "r", encoding="utf-8") as f:
            for item in json.load(f):
                texts.append(item["text"])
                labels.append(item["label"])

    # Feedback data
    if os.path.exists(FEEDBACK_FILE):
        with open(FEEDBACK_FILE, "r", encoding="utf-8") as f:
            try:
                feedback_list = json.load(f)
            except (json.JSONDecodeError, ValueError):
                feedback_list = []
        for item in feedback_list:
            missed_text = item.get("missed_text", "").strip()
            entity_type = item.get("entity_type", "").strip().upper()
            if missed_text and entity_type:
                texts.append(missed_text)
                labels.append(entity_type)

    return texts, labels


def retrain() -> Dict:
    """
    Retrain the privacy classifier using all available data.
    Returns a metrics dict: {accuracy, precision, recall, f1, samples, report}
    """
    texts, labels = _load_all_data()

    if len(texts) < 5:
        raise ValueError(
            f"Not enough training data ({len(texts)} samples). Need at least 5."
        )

    clf = Pipeline([
        ("tfidf", TfidfVectorizer(
            ngram_range=(1, 3),
            min_df=1,
            sublinear_tf=True,
        )),
        ("clf", SGDClassifier(
            loss="modified_huber",
            max_iter=2000,
            tol=1e-3,
            random_state=42,
            class_weight="balanced",
        )),
    ])

    # Cross-validation (if enough samples)
    unique_labels = list(set(labels))
    n_splits = min(5, len(texts) // max(len(unique_labels), 1))
    n_splits = max(2, n_splits)

    if len(texts) >= n_splits * 2:
        cv = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=42)
        cv_scores = cross_val_score(clf, texts, labels, cv=cv, scoring="f1_weighted")
        cv_mean = float(np.mean(cv_scores))
    else:
        cv_mean = None

    # Full fit
    clf.fit(texts, labels)
    preds = clf.predict(texts)

    acc = float(accuracy_score(labels, preds))
    prec = float(precision_score(labels, preds, average="weighted", zero_division=0))
    rec = float(recall_score(labels, preds, average="weighted", zero_division=0))
    f1 = float(f1_score(labels, preds, average="weighted", zero_division=0))
    report = classification_report(labels, preds, zero_division=0)

    # Save model
    os.makedirs(os.path.dirname(MODEL_FILE), exist_ok=True)
    with open(MODEL_FILE, "wb") as fh:
        pickle.dump(clf, fh)

    # Invalidate in-memory cache
    from ml import classifier
    classifier.invalidate_cache()

    try:
        from ml import shield_classifier
        shield_classifier.invalidate_cache()
    except Exception:
        pass

    return {
        "accuracy": round(acc, 4),
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "f1": round(f1, 4),
        "cv_f1": round(cv_mean, 4) if cv_mean is not None else None,
        "samples": len(texts),
        "classes": len(unique_labels),
        "report": report,
    }

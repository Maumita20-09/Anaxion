"""
scikit-learn entity classifier.
Classifies text spans into privacy entity categories using
a TF-IDF + SGDClassifier pipeline trained on seed + feedback data.
"""
import os
import pickle
from typing import List, Dict

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import SGDClassifier
from sklearn.pipeline import Pipeline
from typing import Optional

from config import MODEL_FILE, SEED_FILE
import json

_pipeline: Optional[Pipeline] = None


ENTITY_TYPES = [
    "PERSON", "EMAIL", "PHONE", "ADDRESS", "ACCOUNT",
    "PROJECT", "COMPANY", "API_KEY", "SECRET", "DATE",
    "SSN", "CREDIT_CARD", "URL", "IP_ADDRESS", "OTHER",
]


def _load_seed_data():
    """Load seed training examples from JSON file."""
    if not os.path.exists(SEED_FILE):
        return [], []
    with open(SEED_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    texts = [item["text"] for item in data]
    labels = [item["label"] for item in data]
    return texts, labels


def _get_pipeline() -> Pipeline:
    """Return trained pipeline, loading from disk or training fresh."""
    global _pipeline
    if _pipeline is not None:
        return _pipeline

    if os.path.exists(MODEL_FILE):
        with open(MODEL_FILE, "rb") as f:
            _pipeline = pickle.load(f)
        return _pipeline

    # Train from seed data
    _pipeline = _train_new()
    return _pipeline


def _train_new() -> Pipeline:
    texts, labels = _load_seed_data()

    # Ensure at least one sample per class for safe fitting
    if len(set(labels)) < 2:
        texts = ["example person name"] + texts
        labels = ["PERSON"] + labels

    clf = Pipeline([
        ("tfidf", TfidfVectorizer(
            ngram_range=(1, 3),
            min_df=1,
            sublinear_tf=True,
        )),
        ("clf", SGDClassifier(
            loss="modified_huber",
            max_iter=1000,
            tol=1e-3,
            random_state=42,
            class_weight="balanced",
        )),
    ])
    clf.fit(texts, labels)

    os.makedirs(os.path.dirname(MODEL_FILE), exist_ok=True)
    with open(MODEL_FILE, "wb") as f:
        pickle.dump(clf, f)

    return clf


def classify_entities(entities: List[Dict]) -> List[Dict]:
    """
    Given a list of entity dicts, return ML-classified type predictions.
    Results are advisory — used to validate/override rule-based types.
    """
    if not entities:
        return []

    try:
        clf = _get_pipeline()
    except Exception:
        return []

    texts = [ent["value"] for ent in entities]
    try:
        predictions = clf.predict(texts)
        probas = clf.predict_proba(texts)
        classes = clf.classes_

        results = []
        for i, ent in enumerate(entities):
            pred_label = predictions[i]
            confidence = float(max(probas[i]))
            results.append({
                "value": ent["value"],
                "original_type": ent.get("type"),
                "ml_type": pred_label,
                "confidence": round(confidence, 4),
            })
        return results
    except Exception:
        return []


def invalidate_cache():
    """Force reload of model on next call."""
    global _pipeline
    _pipeline = None

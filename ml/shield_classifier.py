"""
Local Shield intent classifier.
Binary text classifier for allow/block policy intent using scikit-learn.
"""
from __future__ import annotations

import json
import os
import pickle
from dataclasses import dataclass
from typing import Dict, List

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline

from config import BASE_DIR

TRAINING_FILE = os.path.join(BASE_DIR, "data", "shield_training.json")
MODEL_FILE = os.path.join(BASE_DIR, "ml", "shield_model.pkl")

_pipeline: Pipeline | None = None


@dataclass
class ShieldPrediction:
    label: str
    confidence: float
    top_terms: List[str]


def _load_training_data() -> tuple[list[str], list[str]]:
    if not os.path.exists(TRAINING_FILE):
        return [], []
    with open(TRAINING_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    texts = [item["text"] for item in data if item.get("text")]
    labels = [str(item["label"]).lower() for item in data if item.get("text") and item.get("label")]
    return texts, labels


def _build_pipeline() -> Pipeline:
    texts, labels = _load_training_data()
    if not texts or len(set(labels)) < 2:
        raise ValueError("Shield intent training data is missing or incomplete.")

    pipeline = Pipeline([
        ("tfidf", TfidfVectorizer(
            ngram_range=(1, 2),
            analyzer="word",
            lowercase=True,
            min_df=1,
        )),
        ("clf", LogisticRegression(
            max_iter=1000,
            class_weight="balanced",
            random_state=42,
        )),
    ])
    pipeline.fit(texts, labels)
    return pipeline


def _get_pipeline() -> Pipeline:
    global _pipeline
    if _pipeline is not None:
        return _pipeline

    training_mtime = os.path.getmtime(TRAINING_FILE) if os.path.exists(TRAINING_FILE) else 0.0
    model_mtime = os.path.getmtime(MODEL_FILE) if os.path.exists(MODEL_FILE) else 0.0

    if os.path.exists(MODEL_FILE) and model_mtime >= training_mtime:
        try:
            with open(MODEL_FILE, "rb") as f:
                _pipeline = pickle.load(f)
                return _pipeline
        except Exception:
            _pipeline = None

    _pipeline = _build_pipeline()
    _save_pipeline(_pipeline)
    return _pipeline


def _save_pipeline(pipeline: Pipeline) -> None:
    os.makedirs(os.path.dirname(MODEL_FILE), exist_ok=True)
    with open(MODEL_FILE, "wb") as f:
        pickle.dump(pipeline, f)


def predict(prompt: str) -> ShieldPrediction:
    pipeline = _get_pipeline()
    proba = pipeline.predict_proba([prompt])[0]
    classes = list(pipeline.classes_)
    idx = max(range(len(proba)), key=lambda i: proba[i])
    label = str(classes[idx])
    confidence = float(proba[idx])

    top_terms = _top_terms(pipeline, prompt, top_n=4)
    return ShieldPrediction(label=label, confidence=confidence, top_terms=top_terms)


def _top_terms(pipeline: Pipeline, prompt: str, top_n: int = 4) -> List[str]:
    try:
        vectorizer: TfidfVectorizer = pipeline.named_steps["tfidf"]
        analyzer = vectorizer.build_analyzer()
        tokens = analyzer(prompt)
        counts: Dict[str, int] = {}
        for token in tokens:
            counts[token] = counts.get(token, 0) + 1
        ranked = sorted(counts.items(), key=lambda item: (-item[1], -len(item[0]), item[0]))
        return [term for term, _ in ranked[:top_n]]
    except Exception:
        return []


def invalidate_cache() -> None:
    global _pipeline
    _pipeline = None

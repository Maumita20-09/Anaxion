"""
Layer 3 — Sentence-Transformer semantic similarity detector.

Compares each sentence/clause against a library of sensitive phrase
templates using cosine similarity.

IMPORTANT design decision: this layer acts as a SUPPLEMENTARY signal only.
  - It does NOT tokenize entire sentence spans (that would over-redact).
  - Instead, it identifies which type of PII is likely present in a chunk
    so that regex/spaCy results can be cross-validated.
  - Only short, precise sub-spans (named entities extracted from the chunk)
    are added as entities, NOT the whole chunk text.

When no other layer has detected anything in a chunk that semantically
matches a sensitive template, a lightweight "context flag" entity is
emitted whose value is the most likely named token in that chunk
(longest capitalized word sequence or the chunk itself if short).
"""
from typing import List, Dict, Optional
import re
import numpy as np
from config import SENTENCE_MODEL, SEMANTIC_THRESHOLD

_model = None
_template_embeddings = None

# Sensitive phrase templates and the entity type they signal
SENSITIVE_TEMPLATES = [
    # PERSON
    ("my name is",           "PERSON"),
    ("contact person",       "PERSON"),
    ("employee name",        "PERSON"),
    ("full name",            "PERSON"),
    ("I am called",          "PERSON"),
    # DATE
    ("date of birth",        "DATE"),
    ("born on",              "DATE"),
    ("birthday",             "DATE"),
    # IDENTITY NUMBERS
    ("social security number", "SSN"),
    ("national id",          "SSN"),
    ("passport number",      "SSN"),
    # FINANCE
    ("credit card number",   "CREDIT_CARD"),
    ("bank account number",  "ACCOUNT"),
    ("routing number",       "ACCOUNT"),
    ("account number",       "ACCOUNT"),
    ("iban",                 "ACCOUNT"),
    # SECRETS
    ("password is",          "SECRET"),
    ("my password",          "SECRET"),
    ("api key",              "API_KEY"),
    ("secret key",           "SECRET"),
    ("private key",          "API_KEY"),
    ("access token",         "API_KEY"),
    ("authentication token", "API_KEY"),
    # LOCATION
    ("home address",         "ADDRESS"),
    ("residential address",  "ADDRESS"),
    ("mailing address",      "ADDRESS"),
    ("lives at",             "ADDRESS"),
    # CONTACT
    ("email address",        "EMAIL"),
    ("phone number",         "PHONE"),
    ("mobile number",        "PHONE"),
    ("contact number",       "PHONE"),
    # INTERNAL
    ("project codename",     "PROJECT"),
    ("internal project",     "PROJECT"),
    ("confidential project", "PROJECT"),
    ("company confidential", "OTHER"),
    ("trade secret",         "SECRET"),
    ("login credentials",    "SECRET"),
    ("company account",      "ACCOUNT"),
]

# Max characters for a chunk to be considered a "short precise" value
_SHORT_CHUNK_THRESHOLD = 60


def _get_model():
    global _model, _template_embeddings
    if _model is None:
        from sentence_transformers import SentenceTransformer
        _model = SentenceTransformer(SENTENCE_MODEL)
        templates = [t[0] for t in SENSITIVE_TEMPLATES]
        _template_embeddings = _model.encode(templates, convert_to_numpy=True, show_progress_bar=False)
    return _model, _template_embeddings


def _cosine_similarity(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    a_norm = a / (np.linalg.norm(a, axis=1, keepdims=True) + 1e-10)
    b_norm = b / (np.linalg.norm(b, axis=1, keepdims=True) + 1e-10)
    return a_norm @ b_norm.T


def _split_into_sentences(text: str) -> List[str]:
    """Split on sentence boundaries and clause separators."""
    parts = re.split(r'(?<=[.!?;])\s+', text.strip())
    result = []
    for part in parts:
        # Further split on commas only for long parts
        if len(part) > 100:
            sub = re.split(r',\s+', part)
            result.extend(s.strip() for s in sub if len(s.strip()) > 4)
        else:
            if len(part.strip()) > 4:
                result.append(part.strip())
    return result


def _extract_best_span(chunk: str, entity_type: str) -> Optional[str]:
    """
    Extract the most likely sensitive value from a chunk rather than
    returning the whole chunk as the entity value.

    Strategy:
    - For PERSON: return the longest sequence of Title-Case words (≥2 words).
    - For short chunks (≤ threshold): return the chunk itself trimmed.
    - Otherwise: return None (skip — the chunk is too long to be a token value).
    """
    chunk = chunk.strip()

    # If the chunk is short enough, use it as the value directly
    if len(chunk) <= _SHORT_CHUNK_THRESHOLD:
        return chunk

    # For PERSON type: try to extract a name (Title Case sequence)
    if entity_type == "PERSON":
        # Match 2+ consecutive Title-Case words
        names = re.findall(r"\b(?:[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)\b", chunk)
        if names:
            # Return the longest name found
            return max(names, key=len)

    # For ADDRESS: return everything after "at", "in", "to" etc.
    if entity_type == "ADDRESS":
        m = re.search(r"\b(?:at|to|in|address is|lives at|located at)\s+(.+)", chunk, re.IGNORECASE)
        if m:
            candidate = m.group(1).strip().rstrip(".")
            if len(candidate) <= _SHORT_CHUNK_THRESHOLD:
                return candidate

    # Chunk too long and no extraction possible — skip
    return None


def detect(text: str) -> List[Dict]:
    """
    Detect semantically sensitive content.
    Returns entity dicts only for spans where a precise value can be extracted.
    """
    try:
        model, template_embs = _get_model()
    except Exception:
        return []

    sentences = _split_into_sentences(text)
    if not sentences:
        return []

    chunk_embs = model.encode(sentences, convert_to_numpy=True, show_progress_bar=False)
    sims = _cosine_similarity(chunk_embs, template_embs)  # (chunks × templates)

    entities: List[Dict] = []
    seen_values: set = set()

    for i, chunk in enumerate(sentences):
        best_idx = int(np.argmax(sims[i]))
        best_score = float(sims[i][best_idx])

        if best_score < SEMANTIC_THRESHOLD:
            continue

        _, entity_type = SENSITIVE_TEMPLATES[best_idx]

        # Attempt to extract a precise value from the chunk
        extracted = _extract_best_span(chunk, entity_type)
        if extracted is None:
            continue

        # Deduplicate
        key = extracted.lower()
        if key in seen_values:
            continue
        seen_values.add(key)

        # Locate in original text
        start = text.find(extracted)
        end = start + len(extracted) if start != -1 else -1

        entities.append(
            {
                "value": extracted,
                "type": entity_type,
                "layer": "semantic",
                "start": start,
                "end": end,
                "similarity_score": round(best_score, 4),
                "matched_template": SENSITIVE_TEMPLATES[best_idx][0],
            }
        )

    return entities

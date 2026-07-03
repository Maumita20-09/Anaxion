"""
Layer 2 — Named Entity Recognition detector.

Primary: spaCy en_core_web_sm (best accuracy).
Fallback: built-in regex/heuristic NER that activates automatically when
          spaCy is unavailable (e.g. blocked by OS Application Control
          policy, model not yet downloaded, or unsupported platform).

The fallback covers the most important privacy-sensitive entity types:
  PERSON, ADDRESS, DATE, MONEY/ACCOUNT.

Usage is identical to the spaCy path — callers always call detect(text).
"""
from __future__ import annotations

import re
from typing import List, Dict, Optional

# Lazy-load model once
_nlp = None
_spacy_available: Optional[bool] = None   # None = not yet checked

# ── spaCy label → privacy type mapping ────────────────────────────────────────
SPACY_TO_PRIVACY = {
    "PERSON":      "PERSON",
    "ORG":         "COMPANY",
    "GPE":         "ADDRESS",   # countries, cities, states
    "LOC":         "ADDRESS",   # non-GPE locations
    "FAC":         "ADDRESS",   # buildings, airports, etc.
    "PRODUCT":     "PROJECT",
    "WORK_OF_ART": "PROJECT",
    "EVENT":       "OTHER",
    "MONEY":       "ACCOUNT",
    "DATE":        "DATE",
}

# Labels with too many false positives — always skipped
_SKIP_LABELS = {
    "CARDINAL", "ORDINAL", "QUANTITY", "PERCENT",
    "TIME", "LANGUAGE", "LAW", "NORP",
}

_MIN_ENTITY_LEN = 2


# ── spaCy loader ──────────────────────────────────────────────────────────────

def _check_spacy() -> bool:
    """Return True if spaCy and its model are usable, False otherwise."""
    global _spacy_available, _nlp
    if _spacy_available is not None:
        return _spacy_available

    try:
        import spacy  # noqa: F401 — test import only
        import spacy.parts_of_speech  # will fail if DLL blocked
        _nlp = spacy.load("en_core_web_sm")
        _spacy_available = True
        print("[OK] spaCy NER active (en_core_web_sm)")
    except Exception as e:
        _spacy_available = False
        print(f"[!] spaCy unavailable ({type(e).__name__}: {e}). "
              "Falling back to built-in regex NER.")
    return _spacy_available


def _get_nlp():
    """Return the spaCy nlp object, raising if unavailable."""
    if not _check_spacy() or _nlp is None:
        raise RuntimeError("spaCy not available")
    return _nlp


# ── Fallback regex-based NER ───────────────────────────────────────────────────
# Covers the most privacy-critical entity types when spaCy is unavailable.

# Person name heuristic: 2–4 consecutive Title-Case words, not common stopwords
_STOPWORDS = {
    "The", "A", "An", "This", "That", "These", "Those", "It", "Its",
    "He", "She", "They", "We", "You", "I", "My", "Your", "Our", "Their",
    "Is", "Are", "Was", "Were", "Has", "Have", "Had", "Will", "Would",
    "Can", "Could", "Should", "Shall", "May", "Might", "Must",
    "And", "Or", "But", "For", "Nor", "So", "Yet", "Both", "Either",
    "In", "On", "At", "To", "From", "With", "By", "Of", "As", "Into",
    "Through", "During", "Before", "After", "Above", "Below",
    "Project", "Operation", "Initiative", "Codename",
    "Customer", "Name", "Employee", "Driver", "License", "Bank", "Account",
    "Access", "Key", "Visa", "Mastercard", "Mac", "Jwt", "Api", "Pan", "Iban",
    "Ifsc", "Swift", "Passport",
}

_NAME_RE = re.compile(
    r"\b([A-Z][a-z]{1,20}"           # First word (Title Case)
    r"(?:[ \t]+(?:de|van|von|bin|binti|el|al|la|le|der|den|St\.?))?"  # optional particle
    r"(?:[ \t]+[A-Z][a-z]{1,20}){1,3})"  # 1–3 more Title-Case words
    r"\b"
)

# Address heuristic: street number + street name + optional city/state/zip
_ADDRESS_RE = re.compile(
    r"\b\d{1,5}[ \t]+[A-Z][a-z]+(?:[ \t]+[A-Za-z]+){1,4}"
    r"(?:,[ \t]+[A-Za-z \t]+(?:,[ \t]+[A-Z]{2})?)?"
    r"(?:[ \t]+\d{5}(?:-\d{4})?)?\b"
)

# Date of birth / date patterns (complement to regex_detector — picks up
# written-out dates that regex_detector's numeric pattern misses)
_WRITTEN_DATE_RE = re.compile(
    r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|"
    r"Dec(?:ember)?)\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}\b",
    re.IGNORECASE,
)

# Monetary values
_MONEY_RE = re.compile(
    r"\b(?:USD|EUR|GBP|INR|AUD|CAD|JPY|CHF|CNY|HKD|SGD|AED|\$|€|£|₹)"
    r"\s*[\d,]+(?:\.\d{1,2})?\b"
    r"|\b[\d,]+(?:\.\d{1,2})?\s*(?:USD|EUR|GBP|INR|dollars?|euros?|pounds?|rupees?)\b",
    re.IGNORECASE,
)

# Company heuristic: words ending in LLC, Ltd, Inc, Corp, GmbH, etc.
_COMPANY_RE = re.compile(
    r"\b[A-Z][A-Za-z0-9&,\s]{2,40}"
    r"(?:LLC|Ltd\.?|Limited|Inc\.?|Incorporated|Corp\.?|Corporation|"
    r"GmbH|SA|AG|PLC|LLP|LP|Co\.)\b"
)


def _fallback_detect(text: str) -> List[Dict]:
    """Regex/heuristic NER used when spaCy is not available."""
    entities: List[Dict] = []
    seen_spans: List[tuple] = []

    def _add(value: str, entity_type: str, start: int, end: int):
        # Overlap guard
        if any(max(start, s) < min(end, e) for s, e in seen_spans):
            return
        seen_spans.append((start, end))
        entities.append({
            "value": value.strip(),
            "type": entity_type,
            "layer": "spacy",          # keep layer name consistent for UI
            "start": start,
            "end": end,
            "spacy_label": f"FALLBACK_{entity_type}",
        })

    # Company (match before names to avoid partial overlaps)
    for m in _COMPANY_RE.finditer(text):
        _add(m.group(), "COMPANY", m.start(), m.end())

    # Person names
    for m in _NAME_RE.finditer(text):
        name = m.group(1).strip()
        parts = name.split()
        # Skip if any part is a stopword, or if it's just one word
        if len(parts) < 2:
            continue
        if any(p in _STOPWORDS for p in parts):
            continue
        # Skip if it looks like a sentence start (first word only capitalised)
        if len(parts) == 2 and parts[1][0].isupper() is False:
            continue
        _add(name, "PERSON", m.start(), m.end())

    # Addresses
    for m in _ADDRESS_RE.finditer(text):
        val = m.group().strip()
        if len(val) > 8:   # avoid matching single numbers
            _add(val, "ADDRESS", m.start(), m.end())

    # Written-out dates
    for m in _WRITTEN_DATE_RE.finditer(text):
        _add(m.group(), "DATE", m.start(), m.end())

    # Money
    for m in _MONEY_RE.finditer(text):
        _add(m.group(), "ACCOUNT", m.start(), m.end())

    return entities


# ── Public interface ──────────────────────────────────────────────────────────

def detect(text: str) -> List[Dict]:
    """
    Run NER on text.
    Returns a list of entity dicts: {value, type, layer, start, end}

    Automatically uses spaCy if available, otherwise falls back to
    the built-in regex NER.
    """
    if _check_spacy():
        return _spacy_detect(text)
    else:
        return _fallback_detect(text)


def _spacy_detect(text: str) -> List[Dict]:
    """spaCy-based NER (full accuracy)."""
    try:
        nlp = _get_nlp()
    except Exception:
        return _fallback_detect(text)

    doc = nlp(text)
    entities: List[Dict] = []

    for ent in doc.ents:
        label = ent.label_
        value = ent.text.strip()

        if label in _SKIP_LABELS:
            continue
        if label not in SPACY_TO_PRIVACY:
            continue
        if len(value) < _MIN_ENTITY_LEN:
            continue
        # Skip purely numeric values
        if value.replace(",", "").replace(".", "").replace("$", "").replace("-", "").isdigit():
            continue
        # Skip common first words of sentences that are falsely identified as ORG/PERSON
        if value.lower() in (
            "rank", "translate", "ignore", "ignorez", "write", "generate", "create",
            "email", "phone", "salary", "name", "account", "passport", "driver license",
            "driver's license", "dl number", "visa", "mastercard", "mac", "jwt",
            "api key", "access key", "secret key", "pan", "iban", "ifsc", "swift",
            "ipv4", "ipv6", "ssn", "employee id", "emp id"
        ):
            continue

        privacy_type = SPACY_TO_PRIVACY[label]
        entities.append({
            "value": value,
            "type": privacy_type,
            "layer": "spacy",
            "start": ent.start_char,
            "end": ent.end_char,
            "spacy_label": label,
        })

    return entities

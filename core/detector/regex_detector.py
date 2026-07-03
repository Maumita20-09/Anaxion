"""
Layer 1 — Regex-based sensitive entity detector.
Covers: email, phone (US/intl/IN), IP address, credit card, SSN,
        API key/token, date of birth, URL, IBAN, and secret patterns.

Design goals:
  - High precision: avoid false positives on random digit strings.
  - Ordered from most-specific to least-specific so the overlap guard
    prevents the same span being claimed by multiple patterns.
"""
import re
from typing import List, Dict


# ── Luhn check ────────────────────────────────────────────────────────────────
def _luhn_valid(number: str) -> bool:
    """Return True if the digit string passes the Luhn algorithm."""
    digits = [int(c) for c in number if c.isdigit()]
    if len(digits) < 13:
        return False
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


# ── Patterns ─────────────────────────────────────────────────────────────────
# Each entry: (name, entity_type, compiled_regex, validator_fn | None)
# Ordered from most-specific first to avoid partial overlaps.
PATTERNS = [
    # ── AWS Access Key ───────────────────────────────────────────────────────
    (
        "aws_access_key",
        "API_KEY",
        re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
        None,
    ),
    # ── Bearer / API key with explicit prefix ───────────────────────────────
    (
        "bearer_token",
        "API_KEY",
        re.compile(
            r"(?i)(?:bearer|token|api[_\-]?key|secret[_\-]?key|access[_\-]?token)"
            r"\s*[:=]\s*(\S{16,})"
        ),
        None,
    ),
    # ── Password / secret with explicit prefix ──────────────────────────────
    (
        "password",
        "SECRET",
        re.compile(r"(?i)(?:password|passwd|pwd)\s*[:=]\s*(\S+)"),
        None,
    ),
    # ── Email ────────────────────────────────────────────────────────────────
    (
        "email",
        "EMAIL",
        re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}"),
        None,
    ),
    # ── JWT ──────────────────────────────────────────────────────────────────
    (
        "jwt",
        "SECRET",
        re.compile(r"\beyJ[A-Za-z0-9-_=]+\.[A-Za-z0-9-_=]+\.[A-Za-z0-9-_.+/=]*"),
        None,
    ),
    # ── Prefix-based Identifiers ──────────────────────────────────────────────
    (
        "account_number",
        "ACCOUNT",
        re.compile(r"(?i)\b(?:account\s*number|acc\s*no|bank\s*account)\s*[:=\-]?\s*(\d{8,20})\b"),
        None,
    ),
    (
        "passport",
        "DOCUMENT",
        re.compile(r"(?i)\b(?:passport\s*number|passport\s*no|passport)\s*[:=\-]?\s*([A-Z0-9]{6,15})\b"),
        None,
    ),
    (
        "driver_license",
        "DOCUMENT",
        re.compile(r"(?i)\b(?:driver\s*license|dl\s*number|driver\'s\s*license)\s*[:=\-]?\s*([A-Z0-9]{5,20})\b"),
        None,
    ),
    (
        "employee_id",
        "IDENTIFIER",
        re.compile(r"(?i)\b(?:employee\s*id|emp\s*id)\s*[:=\-]?\s*([A-Z0-9\-]{5,15})\b"),
        None,
    ),
    (
        "api_key_generic",
        "API_KEY",
        re.compile(r"(?i)\b(?:api\s*key|access\s*key|secret\s*key)\s*[:=\-]?\s*([A-Za-z0-9_\-]{15,60})\b"),
        None,
    ),
    # ── IBAN (bank account) ──────────────────────────────────────────────────
    (
        "iban",
        "ACCOUNT",
        re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{4}\d{7}(?:[A-Z0-9]?){0,16}\b"),
        None,
    ),
    # ── IFSC (Indian bank routing) ───────────────────────────────────────────
    (
        "ifsc",
        "ACCOUNT",
        re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b"),
        None,
    ),
    # ── SWIFT (BIC) ──────────────────────────────────────────────────────────
    (
        "swift",
        "ACCOUNT",
        re.compile(r"\b[A-Z]{4}[A-Z]{2}[A-Z0-9]{2}(?:[A-Z0-9]{3})?\b"),
        None,
    ),
    # ── Indian PAN Card ──────────────────────────────────────────────────────
    (
        "pan_india",
        "IDENTIFIER",
        re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"),
        None,
    ),
    # ── Credit card — requires Luhn validation ───────────────────────────────
    # Accepts common formats: 16-digit Visa/MC/Discover, 15-digit Amex, 13-digit Visa
    (
        "credit_card",
        "CREDIT_CARD",
        re.compile(
            r"\b(?:4[0-9]{3}[-\s]?[0-9]{4}[-\s]?[0-9]{4}[-\s]?[0-9]{1,4}|"         # Visa 13/16 digits
            r"(?:5[1-5][0-9]{2}|222[1-9]|22[3-9][0-9]|2[3-6][0-9]{2}|27[01][0-9]|2720)[-\s]?[0-9]{4}[-\s]?[0-9]{4}[-\s]?[0-9]{4}|"  # MC
            r"6(?:011|5[0-9]{2})[-\s]?[0-9]{4}[-\s]?[0-9]{4}[-\s]?[0-9]{4}|"          # Discover
            r"3[47][0-9]{2}[-\s]?[0-9]{6}[-\s]?[0-9]{5}|"                        # Amex
            r"3(?:0[0-5]|[68][0-9])[0-9][-\s]?[0-9]{6}[-\s]?[0-9]{4})\b"     # Diners
        ),
        _luhn_valid,
    ),
    # ── SSN — requires dashes or spaces between groups ───────────────────────
    # Plain 9-digit run (e.g. "123456789") is NOT flagged to avoid false positives.
    (
        "ssn",
        "SSN",
        re.compile(r"\b\d{3}[-\s]\d{2}[-\s]\d{4}\b"),
        None,
    ),
    # ── US / international phone number ─────────────────────────────────────
    # Must have at least one separator (space/dash/dot/parens) between groups.
    (
        "phone_us",
        "PHONE",
        re.compile(
            r"(?<!\d)"
            r"(?:\+?1[-.\s]?)?"                      # optional US country code
            r"\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}"
            r"(?!\d)"
        ),
        None,
    ),
    # ── International phone (E.164-ish: +CC followed by 7–12 digits) ────────
    (
        "phone_intl",
        "PHONE",
        re.compile(r"(?<!\d)\+(?!91\b)(?:[1-9]\d{0,2})[-.\s]?\d{2,4}[-.\s]?\d{3,5}(?:[-.\s]?\d{2,5})?(?!\d)"),
        None,
    ),
    # ── Indian mobile number (10 digits starting with 6-9, optionally +91) ──
    (
        "phone_india",
        "PHONE",
        re.compile(r"(?<!\d|[-.])(?:\+91[-.\s]?)?[6-9]\d{9}(?!\d)"),
        None,
    ),
    # ── IPv4 address ─────────────────────────────────────────────────────────
    (
        "ipv4",
        "IP_ADDRESS",
        re.compile(
            r"\b(?:(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\.){3}"
            r"(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\b"
        ),
        None,
    ),
    # ── IPv6 address ─────────────────────────────────────────────────────────
    (
        "ipv6",
        "IP_ADDRESS",
        re.compile(r"(?<![:.\w])(?:[a-fA-F0-9]{1,4}:){1,7}:(?:[a-fA-F0-9]{1,4}:){0,6}[a-fA-F0-9]{1,4}(?![:.\w])|(?<![:.\w])(?:[a-fA-F0-9]{1,4}:){7}[a-fA-F0-9]{1,4}(?![:.\w])|(?<![:.\w])::(?:[a-fA-F0-9]{1,4}:){0,6}[a-fA-F0-9]{1,4}(?![:.\w])"),
        None,
    ),
    # ── MAC address ──────────────────────────────────────────────────────────
    (
        "mac",
        "MAC_ADDRESS",
        re.compile(r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b"),
        None,
    ),
    # ── URL ──────────────────────────────────────────────────────────────────
    (
        "url",
        "URL",
        re.compile(r"https?://[^\s\"'<>]+"),
        None,
    ),
    # ── Address ──────────────────────────────────────────────────────────────
    (
        "address",
        "ADDRESS",
        re.compile(
            r"\b\d{1,5}\s+[A-Z][a-z]+\s+(?:[A-Za-z]+\s+)?(?:St(?:reet)?|Ave(?:nue)?|Rd|Road|Blvd|Boulevard|Ln|Lane|Way|Dr(?:ive)?|Court|Ct|Circle|Cir)\b"
            r"(?:,\s+[A-Za-z\s]+(?:,\s+[A-Z]{2})?)?"
            r"(?:\s+\d{5}(?:-\d{4})?)?\b",
            re.IGNORECASE
        ),
        None,
    ),
    # ── Date (common formats) ────────────────────────────────────────────────
    # Only match when there is context that looks like a date (slashes or dashes)
    (
        "date",
        "DATE",
        re.compile(
            r"\b(?:"
            r"\d{1,2}[/\-\.]\d{1,2}[/\-\.]\d{2,4}|"   # DD/MM/YYYY or MM/DD/YYYY
            r"\d{4}[/\-\.]\d{2}[/\-\.]\d{2}"            # YYYY-MM-DD
            r")\b"
        ),
        None,
    ),
    # ── Hex API key (32–64 hex chars) — lower priority, only if no other match ─
    (
        "api_key_hex",
        "API_KEY",
        re.compile(r"\b[a-fA-F0-9]{32,64}\b"),
        None,
    ),
]


def detect(text: str) -> List[Dict]:
    """
    Run all regex patterns against text.
    Returns a list of entity dicts: {value, type, layer, start, end}
    """
    entities: List[Dict] = []
    seen_spans: List[tuple] = []

    for name, entity_type, pattern, validator in PATTERNS:
        for match in pattern.finditer(text):
            if pattern.groups > 0:
                start, end = match.start(1), match.end(1)
                raw_value = match.group(1)
            else:
                start, end = match.start(), match.end()
                raw_value = match.group()

            # Skip if this span overlaps with an already-captured span
            if any(max(start, s) < min(end, e) for s, e in seen_spans):
                continue

            # Run optional validator (e.g. Luhn for credit cards)
            if validator is not None:
                digits_only = re.sub(r"\D", "", raw_value)
                if not validator(digits_only):
                    continue

            seen_spans.append((start, end))
            entities.append(
                {
                    "value": raw_value,
                    "type": entity_type,
                    "layer": "regex",
                    "start": start,
                    "end": end,
                    "pattern_name": name,
                }
            )

    return entities

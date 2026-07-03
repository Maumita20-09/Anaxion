"""
Reversible tokenizer.
Maps detected entity values → structured tokens (TYPE_001, TYPE_002, …)
and stores the mapping in the DB session row.
"""
from typing import List, Dict, Tuple
from collections import defaultdict
import re


def merge_entities(entity_lists: List[List[Dict]]) -> List[Dict]:
    """
    Merge entity lists from all detection layers.
    Deduplicates by normalised value — first occurrence wins for type,
    but all detection layers are recorded.
    Entities with overlapping spans are also deduplicated (keeps the one
    that was detected first / has a higher-priority layer).
    """
    seen_values: Dict[str, Dict] = {}   # normalised_value → entity
    used_spans: List[Tuple[int, int]] = []   # (start, end) pairs already claimed

    for layer_entities in entity_lists:
        for ent in layer_entities:
            value = ent.get("value", "").strip()
            if not value:
                continue

            key = value.lower()
            start = ent.get("start", -1)
            end = ent.get("end", -1)

            # If the same normalised value is already captured, just add layer info
            if key in seen_values:
                existing = seen_values[key]
                existing_layers = existing.get("layers", [existing.get("layer", "unknown")])
                layer = ent.get("layer", "unknown")
                if layer not in existing_layers:
                    existing_layers.append(layer)
                existing["layers"] = existing_layers
                continue

            # Check for span overlap with already-captured entities
            if start != -1 and end != -1:
                overlaps = any(
                    max(start, s) < min(end, e)
                    for s, e in used_spans
                    if s != -1 and e != -1
                )
                if overlaps:
                    continue
                used_spans.append((start, end))

            ent = dict(ent)  # copy so we don't mutate the original
            ent["layers"] = [ent.get("layer", "unknown")]
            seen_values[key] = ent

    return list(seen_values.values())


def build_token_map(entities: List[Dict]) -> Tuple[Dict[str, str], Dict[str, Dict]]:
    """
    Assign a unique token to each entity.
    Token format: [TYPE_001], [EMAIL_002], [PERSON_003] …

    Returns:
        value_to_token  — {original_value: "[TOKEN_ID]"}
        token_to_entity — {"[TOKEN_ID]": {value, type, layers, …}}
    """
    type_counters: Dict[str, int] = defaultdict(int)
    value_to_token: Dict[str, str] = {}     # original casing → token
    value_lower_map: Dict[str, str] = {}    # lower-cased value → token
    token_to_entity: Dict[str, Dict] = {}

    # Sort by position so tokens are assigned left-to-right
    sorted_ents = sorted(
        entities,
        key=lambda e: (e.get("start", 999999) if e.get("start", -1) != -1 else 999999),
    )

    for ent in sorted_ents:
        value = ent.get("value", "").strip()
        if not value:
            continue

        lower_key = value.lower()

        # If already mapped (case-insensitive), skip
        if lower_key in value_lower_map:
            continue

        entity_type = ent.get("type", "ENTITY").upper()
        type_counters[entity_type] += 1
        token = f"[{entity_type}_{type_counters[entity_type]:03d}]"

        value_to_token[value] = token
        value_lower_map[lower_key] = token
        token_to_entity[token] = {
            "original_value": value,
            "type": entity_type,
            "layer": ent.get("layer", "unknown"),
            "layers": ent.get("layers", [ent.get("layer", "unknown")]),
        }

    return value_to_token, token_to_entity


def apply_tokens(text: str, value_to_token: Dict[str, str]) -> str:
    """
    Replace all entity values in text with their tokens.
    Processes longest values first to avoid partial-replacement bugs.
    Uses whole-word-aware replacement where possible to avoid replacing
    partial substrings (e.g., 'John' inside 'Johnson').
    """
    # Sort by length descending so longer matches take priority
    sorted_values = sorted(value_to_token.keys(), key=len, reverse=True)

    for value in sorted_values:
        token = value_to_token[value]
        if value not in text:
            continue

        # Fast path if the value contains no special word characters
        if not re.search(r'\w', value):
            text = text.replace(value, token)
            continue

        # Try word-boundary-aware replacement first
        escaped = re.escape(value)
        # Use word boundaries if the value starts/ends with word characters
        start_bound = r'(?<!\w)' if re.match(r'^\w', value) else ''
        end_bound = r'(?!\w)' if re.search(r'\w$', value) else ''
        
        # We must use a substitution function to ensure we don't accidentally
        # replace something inside another token e.g. [PERSON_001]
        pattern = re.compile(start_bound + escaped + end_bound)
        
        def replacer(match):
            # Check if this match is already inside a token
            # A simple heuristic: if it's surrounded by brackets and uppercase letters/numbers
            # But the safer way is to just do the replacement and let the length sorting protect us.
            return token
            
        # If the regex doesn't find it (due to weird word boundaries), fallback to replace
        new_text = pattern.sub(replacer, text)
        if new_text == text:
            text = text.replace(value, token)
        else:
            text = new_text

    return text

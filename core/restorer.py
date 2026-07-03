"""
Reverse token restorer.
Replaces tokens in the LLM response back to their original values.
Emits step-by-step restoration events for the live visualizer.
"""
from typing import Dict, List, Tuple


def restore(text: str, token_to_entity: Dict[str, Dict]) -> Tuple[str, List[Dict]]:
    """
    Replace all tokens in `text` with their original values.

    Returns:
        restored_text  — fully restored string
        steps          — list of restoration steps for the live visualizer
                         [{token, original_value, type, before, after}, …]
    """
    steps: List[Dict] = []
    current_text = text

    # Sort tokens so longer tokens are replaced first (avoids prefix collisions)
    ordered_tokens = sorted(token_to_entity.keys(), key=len, reverse=True)

    for token in ordered_tokens:
        if token not in current_text:
            continue

        entity = token_to_entity[token]
        original = entity["original_value"]

        before_snippet = _snippet(current_text, token)
        current_text = current_text.replace(token, original)
        after_snippet = _snippet(current_text, original)

        steps.append(
            {
                "token": token,
                "original_value": original,
                "type": entity.get("type", "UNKNOWN"),
                "before": before_snippet,
                "after": after_snippet,
            }
        )

    return current_text, steps


def _snippet(text: str, target: str, context: int = 40) -> str:
    """Return a short snippet around target in text."""
    idx = text.find(target)
    if idx == -1:
        return text[:80]
    start = max(0, idx - context)
    end = min(len(text), idx + len(target) + context)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(text) else ""
    return f"{prefix}{text[start:end]}{suffix}"

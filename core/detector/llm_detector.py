"""
Deprecated pre-vault Gemini discovery helper.

The governance POC intentionally disables any raw-text LLM discovery before Vault.
This module stays inert so the safe boundary cannot be bypassed accidentally.
"""
from typing import Dict, List


def detect(text: str) -> List[Dict]:
    """Return no entities. Pre-vault LLM discovery is disabled by design."""
    return []

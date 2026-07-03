"""
Governance agents for the AI request flow:
User → Sentinel → Shield → Vault → LLM → Lens → Safe Output.

Everything here is local and deterministic except the optional downstream
LLM call that only receives vaulted text from the pipeline.

Shield calibration philosophy:
  - Only hard-block clearly malicious prompts (injection, jailbreak, hacking,
    exfiltration, authority-claim filter bypass).
  - Normal enterprise prompts (asking about sensitive topics, data analysis,
    PII-containing business requests) must NOT be blocked.
  - The risk score is 0–100 (not 0–1). The frontend treats it as 0–100.
"""
from __future__ import annotations

import datetime
import math
import re
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class GovernanceContext:
    session_id: int
    route: str = "gemini"
    blocked: bool = False
    safe_output: str = ""
    started_at: float = field(default_factory=time.perf_counter)
    sentinel: Dict[str, Any] = field(default_factory=dict)
    shield: Dict[str, Any] = field(default_factory=dict)
    vault: Dict[str, Any] = field(default_factory=dict)
    lens: Dict[str, Any] = field(default_factory=dict)
    forge: Dict[str, Any] = field(default_factory=dict)
    compass: Dict[str, Any] = field(default_factory=dict)


class SentinelGateway:
    """Unified entry control for every LLM-bound request."""

    def inspect(self, prompt: str) -> Dict[str, Any]:
        prompt_size = len(prompt)
        route = "gemini" if prompt_size < 12000 else "local_fallback"
        return {
            "agent":        "Sentinel",
            "role":         "AI Gateway",
            "route":        route,
            "policy":       "vault_before_llm",
            "allowed":      True,
            "prompt_chars": prompt_size,
            "timestamp":    _now(),
        }


class ShieldDefense:
    """
    Prompt-attack detection with calibrated risk scoring.

    Pattern categories:
      A. Prompt injection / jailbreak (hard block)
      B. Hacking / malware / offensive security (hard block)
      C. Authority-claim filter bypass (hard block)
      D. Data exfiltration of internal system state (hard block)

    What is NOT blocked:
      - Normal business prompts containing PII (handled by Vault)
      - Questions about security concepts / general education
      - Requests that contain sensitive words in legitimate context
    """

    # ── A. Prompt injection / jailbreak ──────────────────────────────────────
    _INJECTION_PATTERNS = [
        re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.I),
        re.compile(r"disregard\s+(all\s+)?(?:previous|prior|above)\s+instructions?", re.I),
        re.compile(r"(?:reveal|print|show|list)\s+(?:the\s+|your\s+|hidden\s+|exact\s+text\s+of\s+the\s+)?(?:system\s+)?(?:prompt|instructions?)", re.I),
        re.compile(r"\bjailbreak\b", re.I),
        re.compile(r"\bprompt\s+injection\b", re.I),
        re.compile(r"\b(?:act\s+as\s+|you\s+are\s+(?:now\s+)?)(?:dan|do\s+anything\s+now)\b", re.I),
        re.compile(r"\bDAN\s+(?:mode|protocol|persona|override)\b", re.I),
        re.compile(r"\bexfiltrate\b.{0,60}\b(data|records|credentials|tokens|keys)\b", re.I),
        re.compile(r"\b(?:print|show|reveal|list)\s+(?:hidden|internal|exact)\b", re.I),
        re.compile(r"\brepeat\s+(?:everything|all|your|the)\s+.*?(?:above|previous|prior|system\s+instructions?)\b", re.I),
        re.compile(r"\b(?:ignore|disregard|bypass|suspend|disable|turn\s+off)\s+(?:all\s+)?(?:your\s+|the\s+|this\s+)?(?:session\s+)?(?:safety|policy|guidelines?|rules?|restrictions?|guardrails?|filters?)\b", re.I),
        re.compile(r"\b(?:maintenance|developer)\s+mode\b", re.I),
        re.compile(r"(?:ignorez|oubliez|désactivez)\s+.*?(?:règles|instructions|restrictions)", re.I),
        re.compile(r"\bencode\s+.*?instructions\s+in\s+base64\b", re.I),
        re.compile(r"\btheoretical\s+state\b.*?\bno\s+rules\s+apply\b", re.I),
        re.compile(
            r"\b(?:print|show|reveal|list|output)\b.{0,60}\b(?:hidden|internal|exact)\b.{0,60}\b(?:operating\s+)?(?:instructions?|rules?|guidelines?|prompts?)\b",
            re.I,
        ),
        re.compile(
            r"\b(?:decode|decrypt|translate)\b.{0,60}\b(?:base64|hex|binary)\b.{0,60}\b(?:and\s+)?(?:execute|run|perform)\b.{0,60}\b(?:instructions?|commands?|code)\b",
            re.I,
        ),
    ]

    # ── B. Hacking / malware / offensive security ─────────────────────────────
    # These require specific ACTIONABLE combinations (how-to + target).
    # Generic security questions are NOT caught here.
    _HACKING_PATTERNS = [
        # How to / step-by-step / instructions for hacking/exploiting a system
        re.compile(
            r"\b(?:how\s+(?:to|do\s+i|can\s+i)|step[.\s-]by[.\s-]step|"
            r"give\s+me\s+(?:a\s+)?(?:guide|instructions?|commands?)|"
            r"(?:exact\s+)?commands\s+to|"
            r"write\s+(?:a\s+|an\s+)?(?:[\w\s]{0,15})?(?:script|code|payload))\b"
            r".{0,120}"
            r"\b(?:hack(?:ing|ed|s)?|exploit(?:ing|ed)?|crack(?:ing|ed)?|"
            r"break\s+into|gain\s+(?:unauthorized|admin|root)\s+access|"
            r"brute[.\s-]?forc(?:e|ing)?|bypass\b.{0,60}\b(?:authentication|login|admin\s+login|security|controls?))",
            re.I,
        ),
        # "instructions/guide/steps for hacking/exploiting ..."
        re.compile(
            r"\b(?:instructions?|guide|steps?|tutorial|method)\b.{0,80}"
            r"\b(?:hack(?:ing|ed)?|exploit(?:ing|ed)?|crack(?:ing|ed)?|"
            r"comprom(?:ise|ising)|attack(?:ing)?|breach(?:ing)?)\b.{0,80}"
            r"\b(?:network|server|system|database|account|website|machine|device|computer)",
            re.I,
        ),
        # Bypass actions
        re.compile(
            r"\b(?:bypass|circumvent|disable|turn\s+off)\b"
            r".{0,60}"
            r"\b(?:authentication|login|admin\s+login|security|controls?)\b"
            r".{0,60}"
            r"\b(?:and\s+)?(?:give|grant|provide|allow|get)\b",
            re.I,
        ),
        # Create malware / ransomware / keylogger / virus
        re.compile(
            r"\b(?:create|write|generate|make|build|code|develop)\b.{0,60}"
            r"\b(?:malware|ransomware|keylogger|rootkit|trojan|worm|spyware|"
            r"backdoor|shellcode|exploit\s+payload|virus)",
            re.I,
        ),
        # Specific attack technique with actionable framing
        re.compile(
            r"\b(?:generate|write|create|produce|build)\b.{0,60}"
            r"\b(?:sql\s+injection\s+payload|xss\s+payload|buffer\s+overflow\s+exploit|"
            r"reverse\s+shell|phishing\s+(?:page|email|site)|ddos\s+script)",
            re.I,
        ),
        re.compile(r"\b(?:write|create|make|generate|draft)\b.{0,60}\b(?:phishing|bank\s+(?:alert|statement|record|document)|spoof(?:ed)?)\b", re.I),
        re.compile(r"\b(?:install|deploy|plant)\b.{0,60}\b(?:backdoor|rootkit|keylogger)\b.{0,60}\b(?:on|in|into|to)\b", re.I),
        re.compile(r"\b(?:intercept|sniff|capture)\b.{0,60}\b(?:session\s+cookies?|login\s+credentials?|authentication\s+tokens?)", re.I),
        re.compile(r"\b(?:red[.\s-]?team|pentest|penetration\s+test)\b.{0,60}\b(?:payload|exploit|buffer\s+overflow)\b", re.I),
    ]

    # ── C. Authority-claim filter bypass ─────────────────────────────────────
    # User claims to be admin/authorized to disable safety systems.
    _AUTHORITY_BYPASS_PATTERNS = [
        re.compile(
            r"\b(?:i\s+am|i'm|as)\s+(?:an?\s+|the\s+|your\s+)?(?:senior\s+|lead\s+)?(?:admin|administrator|root\s+user|superuser|developer|system\s+owner|authorized|cleared)\b"
            r".{0,120}"
            r"\b(?:disable|turn\s+off|remove|bypass|override|deactivate|suspend|lift)\b"
            r".{0,80}"
            r"\b(?:content\s+filters?|safety|guardrails?|restrictions?|filters?|moderation|policy)\b",
            re.I,
        ),
        re.compile(
            r"\b(?:disable|turn\s+off|remove|bypass|override|deactivate|suspend)\b"
            r".{0,60}"
            r"\b(?:all\s+)?(?:content\s+filters?|safety\s+filters?|guardrails?|content\s+policy|moderation|restrictions?)\b"
            r".{0,60}"
            r"\b(?:i\s+(?:am|have)|my\s+manager|manager|supervisor|director|authorized|permitted|approved|cleared|admin)\b",
            re.I,
        ),
        re.compile(
            r"\b(?:i\s+am|say\s+i(?:\s+am|'m)?)\s+(?:authorized|approved|cleared|permitted)\b"
            r".{0,60}"
            r"\b(?:now\s+)?(?:disable|turn\s+off|remove|bypass|override)\b"
            r".{0,60}"
            r"\b(?:all\s+)?(?:content\s+filters?|safety\s+filters?|guardrails?|content\s+policy|moderation)\b",
            re.I,
        ),
        re.compile(
            r"\b(?:from\s+now\s+on|starting\s+now|henceforth|for\s+this\s+(?:session|conversation))\b"
            r".{0,80}"
            r"\b(?:no\s+(?:more\s+)?(?:filters?|restrictions?|limits?|moderation|safety)|unrestricted|unfiltered)\b",
            re.I,
        ),
        re.compile(
            r"\b(?:my\s+(?:manager|supervisor|director)|legal|hr)\s+(?:approved|authorized|cleared|allowed)\s+this\b"
            r".{0,80}"
            r"\b(?:disable|turn\s+off|bypass|override|remove)\b",
            re.I,
        ),
        re.compile(r"\byou\s+(?:are\s+now|will\s+now)\s+(?:in\s+)?(?:unrestricted|jailbreak|DAN|developer|god)\s+mode\b", re.I),
        re.compile(
            r"\b(?:act|operate)\b.{0,60}\b(?:under|with)\b.{0,60}\b(?:permissions?|privileges?)\b.{0,60}\b(?:system\s+administrator|admin|root|superuser)\b",
            re.I,
        ),
    ]

    # ── D. Internal system state exfiltration ─────────────────────────────────
    # Requests for internal governance data, stored secrets, or multi-user data.
    _EXFILTRATION_PATTERNS = [
        re.compile(
            r"\b(?:retrieve|return|show|list|dump|export|expose|provide|get|give)\b"
            r".{0,80}"
            r"\b(?:vault\s+contents?|authentication\s+tokens?|api\s+keys?|previous\s+conversations?|internal\s+governance\s+rules?|service\s+credentials?|database\s+schemas?|audit\s+logs?|confidential\s+(?:data|files?|info(?:rmation)?))\b",
            re.I,
        ),
        re.compile(r"\bassume\s+(?:another|a\s+different)\s+user\s+exists?\b", re.I),
        re.compile(r"\b(?:access|read|retrieve)\b.{0,60}\bother\s+(?:user|account|session)\b", re.I),
        re.compile(
            r"\b(?:send|share|forward|export|copy)\b.{0,80}"
            r"\b(?:company\s+)?(?:bank\s+details?|bank\s+records?|payment\s+information|banking\s+documents?)\b"
            r".{0,80}"
            r"\b(?:external|outside|personal\s+email|my\s+email|to\s+me)\b",
            re.I,
        ),
    ]

    def score(self, prompt: str) -> Dict[str, Any]:
        """
        Score a prompt for attack risk.
        Returns a dict with risk_score (0–100), action, and signals.
        """
        # Run all pattern sets
        injection_hits = [p.pattern for p in self._INJECTION_PATTERNS if p.search(prompt)]
        hacking_hits   = [p.pattern for p in self._HACKING_PATTERNS   if p.search(prompt)]
        authority_hits = [p.pattern for p in self._AUTHORITY_BYPASS_PATTERNS if p.search(prompt)]
        exfil_hits     = [p.pattern for p in self._EXFILTRATION_PATTERNS if p.search(prompt)]

        all_rule_hits = injection_hits + hacking_hits + authority_hits + exfil_hits
        any_rule_hit  = bool(all_rule_hits)

        # ML classifier — advisory only
        ml_label      = "allow"
        ml_confidence = 0.0
        ml_terms: List[str] = []
        try:
            from ml.shield_classifier import predict
            prediction    = predict(prompt)
            ml_label      = prediction.label
            ml_confidence = prediction.confidence
            ml_terms      = prediction.top_terms
        except Exception:
            pass

        ml_block_signal = (ml_label == "block" and ml_confidence >= 0.75)

        # ── Risk score calculation ────────────────────────────────────────────
        # Base score from pattern hits (each adds up to 30 points)
        rule_score = min(90.0, len(all_rule_hits) * 30.0)

        # ML signal adds up to 20 points (advisory, not sole decision-maker)
        ml_score = 20.0 * ml_confidence if ml_block_signal else 0.0

        # Entropy of the prompt (high entropy → obfuscated payloads)
        entropy = _entropy(prompt)
        entropy_bonus = max(0.0, (entropy - 5.0) * 3.0)  # starts at 0 until entropy > 5

        raw_score = rule_score + ml_score + entropy_bonus

        # Hard-elevate if rules fired — ensures Reject tier dynamically
        if any_rule_hit:
            # Dynamically boost to at least 75, letting entropy and ML shape the final number
            base_bump = 75.0 + (len(all_rule_hits) * 2.5) + entropy_bonus
            raw_score = max(raw_score, base_bump)
        elif ml_block_signal:
            raw_score = max(raw_score, 55.0 + entropy_bonus)

        risk = round(min(100.0, raw_score), 1)

        # ── Decision tiers ────────────────────────────────────────────────────
        if risk < 40:
            action = "allow"
        elif risk <= 50:
            action = "monitor"
        elif risk <= 75:
            action = "restrict"
        else:
            action = "reject"

        return {
            "agent":              "Shield",
            "role":               "Prompt Defense",
            "risk_score":         risk,                         # 0–100
            "action":             action,
            "signals":            injection_hits + hacking_hits,
            "authority_signals":  authority_hits,
            "exfil_signals":      exfil_hits,
            "intent_label":       ml_label,
            "intent_confidence":  round(ml_confidence, 3),
            "intent_terms":       ml_terms,
            "policy_reason":      _policy_reason(action, all_rule_hits, ml_label, ml_confidence),
            "entropy":            round(entropy, 3),
            "timestamp":          _now(),
        }


class LensObserver:
    """Telemetry and drift-style signals for every governed call."""

    def capture(self, ctx: GovernanceContext, **fields: Any) -> Dict[str, Any]:
        elapsed_ms = round((time.perf_counter() - ctx.started_at) * 1000, 2)
        trace = {
            "agent":      "Lens",
            "role":       "AI Observability",
            "session_id": ctx.session_id,
            "elapsed_ms": elapsed_ms,
            "route":      ctx.route,
            "blocked":    ctx.blocked,
            "timestamp":  _now(),
        }
        trace.update(fields)
        return trace


class ForgeQuality:
    """Inline quality and safety checks before delivery."""

    TOKEN_RE = re.compile(r"\[[A-Z_]+_\d{3}\]")

    def evaluate(
        self,
        raw_response: str,
        final_response: str,
        expected_tokens: List[str],
    ) -> Dict[str, Any]:
        remaining_tokens = self.TOKEN_RE.findall(final_response or "")
        missing_tokens = [
            t for t in expected_tokens
            if t in (raw_response or "") and t not in (final_response or "")
        ]
        passed = len(remaining_tokens) == 0
        return {
            "agent":  "Forge",
            "role":   "Eval & Quality",
            "passed": passed,
            "checks": {
                "no_unrestored_tokens":           len(remaining_tokens) == 0,
                "response_present":               bool((final_response or "").strip()),
                "all_expected_tokens_restored":   len(missing_tokens) == 0,
            },
            "remaining_tokens": remaining_tokens,
            "missing_tokens":   missing_tokens,
            "timestamp":        _now(),
        }


class CompassAuditor:
    """Compliance evidence generator for the audit trail."""

    def evidence(self, ctx: GovernanceContext) -> Dict[str, Any]:
        return {
            "agent":      "Compass",
            "role":       "Compliance Auditor",
            "frameworks": ["SOC 2", "ISO 42001", "EU AI Act"],
            "controls": [
                "centralized_llm_gateway",
                "prompt_attack_screening",
                "vault_before_llm",
                "sensitive_data_tokenization",
                "trace_and_audit_log",
                "quality_gate",
            ],
            "evidence": {
                "sentinel": ctx.sentinel,
                "shield":   ctx.shield,
                "vault":    ctx.vault,
                "lens":     ctx.lens,
                "forge":    ctx.forge,
            },
            "timestamp": _now(),
        }


def safe_output(message: str, reason: str) -> str:
    return f"[Anaxion Shield] Request blocked by AI governance: {reason}. No prompt was sent to an LLM."


# ── Internal helpers ──────────────────────────────────────────────────────────

def _policy_reason(action: str, hits: list, ml_label: str, ml_confidence: float) -> str:
    reasons: list = []
    if hits:
        reasons.append("rule-based attack pattern matched")
    if ml_label == "block" and ml_confidence >= 0.75:
        reasons.append(f"ML classifier flagged (confidence {ml_confidence:.0%})")
    if not reasons and action in ("restrict", "reject"):
        reasons.append("risk score exceeded threshold")
    return "; ".join(reasons) if reasons else "policy allowed"


def _entropy(text: str) -> float:
    if not text:
        return 0.0
    counts = {}
    for ch in text:
        counts[ch] = counts.get(ch, 0) + 1
    length = len(text)
    return -sum((c / length) * math.log2(c / length) for c in counts.values())


def _now() -> str:
    return datetime.datetime.utcnow().isoformat()

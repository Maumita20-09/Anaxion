"""
Main AI governance pipeline orchestrator.
Runs Sentinel, Shield, Vault, protected LLM routing, Lens, Forge, and Compass.

Vault is the hard boundary: raw user data is never sent to an LLM before
tokenization.

Session lifecycle:
  routes.py creates the Session row and passes session_id here.
  run_pipeline() never creates a new Session — it only updates the
  existing row, avoiding any race condition.
"""
import datetime
import json
from typing import Any, Dict, List, Optional

from google import genai

from config import GEMINI_API_KEY, GEMINI_MODEL, GEMINI_FALLBACK_MODELS
from core.detector import regex_detector, semantic_detector, spacy_detector
from core.governance import (
    CompassAuditor,
    ForgeQuality,
    GovernanceContext,
    LensObserver,
    SentinelGateway,
    ShieldDefense,
    safe_output,
)
from core.restorer import restore
from core.tokenizer import apply_tokens, build_token_map, merge_entities
from db.database import get_db_session
from db.models import AuditLog, Session as SessionModel, TokenMap


def _emit(socketio, event: str, data: Dict):
    """Emit a SocketIO event when a transport is available."""
    if socketio:
        try:
            socketio.emit(event, data)
        except Exception:
            pass  # Don't let emit failures abort the pipeline


def _log_audit(db, session_id: int, event_type: str, payload: Any):
    entry = AuditLog(
        session_id=session_id,
        event_type=event_type,
        payload=json.dumps(payload) if not isinstance(payload, str) else payload,
        created_at=datetime.datetime.utcnow(),
    )
    db.add(entry)
    db.commit()


def run_pipeline(prompt: str, socketio, session_id: int) -> Dict:
    """
    Execute the privacy pipeline for a given prompt.
    session_id must refer to an already-existing Session row created
    by the API route before this function is called.
    """
    db = get_db_session()

    try:
        # Fetch the existing session (created by routes.py)
        session = db.query(SessionModel).filter_by(id=session_id).first()
        if session is None:
            # Fallback: create it if somehow it wasn't created upstream
            session = SessionModel(original_prompt=prompt, status="processing")
            db.add(session)
            db.commit()
            db.refresh(session)
            session_id = session.id
        else:
            # Update in case prompt changed
            session.original_prompt = prompt
            session.status = "processing"
            db.commit()

        ctx = GovernanceContext(session_id=session_id)
        sentinel = SentinelGateway()
        shield = ShieldDefense()
        lens = LensObserver()
        forge = ForgeQuality()
        compass = CompassAuditor()

        # ── Stage 1: Sentinel gateway ────────────────────────────────────────
        ctx.sentinel = sentinel.inspect(prompt)
        ctx.route = ctx.sentinel["route"]

        _emit(socketio, "pipeline:prompt_received", {
            "session_id": session_id,
            "prompt": prompt,
            "timestamp": datetime.datetime.utcnow().isoformat(),
        })
        _log_audit(db, session_id, "prompt_received", {"prompt": prompt})
        _emit(socketio, "governance:sentinel", ctx.sentinel)
        _log_audit(db, session_id, "sentinel_gateway", ctx.sentinel)

        # ── Stage 2: Shield prompt defense ───────────────────────────────────
        ctx.shield = shield.score(prompt)
        _emit(socketio, "governance:shield", ctx.shield)
        _log_audit(db, session_id, "shield_prompt_defense", ctx.shield)

        if ctx.shield["action"] in ("restrict", "reject"):
            ctx.blocked = True
            reason = ctx.shield.get("policy_reason", "policy violation")
            ctx.safe_output = (
                f"[Anaxion Shield] Request blocked by AI governance: {reason}. "
                f"No prompt was forwarded to any LLM."
            )
            ctx.lens  = lens.capture(ctx, phase=f"blocked_by_shield_{ctx.shield['action']}")
            ctx.forge  = forge.evaluate("", ctx.safe_output, [])
            ctx.compass = compass.evidence(ctx)

            session.final_response = ctx.safe_output
            session.entity_count = 0
            session.token_count = 0
            session.status = "blocked"
            db.commit()

            _emit(socketio, "governance:lens",   ctx.lens)
            _emit(socketio, "governance:forge",  ctx.forge)
            _emit(socketio, "governance:compass", ctx.compass)
            _emit(socketio, "pipeline:final_response", {
                "session_id":        session_id,
                "final_response":    ctx.safe_output,
                "restoration_steps": [],
            })
            _emit(socketio, "pipeline:audit_saved", {
                "session_id": session_id,
                "timestamp":  datetime.datetime.utcnow().isoformat(),
            })
            _log_audit(db, session_id, "lens_observability",        ctx.lens)
            _log_audit(db, session_id, "forge_quality_gate",        ctx.forge)
            _log_audit(db, session_id, "compass_compliance_evidence", ctx.compass)

            return {
                "session_id":      session_id,
                "original_prompt": prompt,
                "protected_prompt": None,
                "raw_response":    None,
                "final_response":  ctx.safe_output,
                "entities":        [],
                "token_map":       [],
                "governance":      _governance_summary(ctx),
                "restoration_steps": [],
            }

        # "monitor" — log warning but continue
        if ctx.shield["action"] == "monitor":
            _emit(socketio, "pipeline:monitor_warning", {
                "session_id":  session_id,
                "risk_score":  ctx.shield["risk_score"],
                "message":     "Elevated risk — proceeding with enhanced monitoring.",
            })

        # ── Stage 3: Regex detection ─────────────────────────────────────────
        regex_entities = regex_detector.detect(prompt)
        _emit(socketio, "pipeline:layer_regex", {
            "session_id": session_id,
            "entities":   regex_entities,
            "count":      len(regex_entities),
        })

        # ── Stage 4: spaCy NER ───────────────────────────────────────────────
        spacy_entities = spacy_detector.detect(prompt)
        _emit(socketio, "pipeline:layer_spacy", {
            "session_id": session_id,
            "entities":   spacy_entities,
            "count":      len(spacy_entities),
        })

        # ── Stage 5: Semantic similarity ─────────────────────────────────────
        semantic_entities = semantic_detector.detect(prompt)
        _emit(socketio, "pipeline:layer_semantic", {
            "session_id": session_id,
            "entities":   semantic_entities,
            "count":      len(semantic_entities),
        })

        # ── Stage 6: ML entity classification ────────────────────────────────
        ml_results: List[Dict] = []
        try:
            from ml.classifier import classify_entities
            pre_merge = merge_entities([regex_entities, spacy_entities, semantic_entities])
            ml_results = classify_entities(pre_merge)
        except Exception:
            pass

        _emit(socketio, "pipeline:ml_classification", {
            "session_id":     session_id,
            "classifications": ml_results,
        })

        # ── Stage 7: Pre-vault LLM discovery (intentionally skipped) ─────────
        # Raw user data MUST be vaulted before any LLM sees it.
        llm_entities: List[Dict] = []
        _emit(socketio, "pipeline:layer_llm", {
            "session_id": session_id,
            "entities":   llm_entities,
            "count":      0,
            "note":       "Pre-vault LLM discovery skipped. Raw data must be vaulted first.",
        })

        # ── Stage 8: Merge all detection results ─────────────────────────────
        all_entities = merge_entities([
            regex_entities, spacy_entities, semantic_entities, llm_entities
        ])
        _emit(socketio, "pipeline:entities_detected", {
            "session_id": session_id,
            "entities":   all_entities,
            "total":      len(all_entities),
        })
        _log_audit(db, session_id, "entities_detected", {"count": len(all_entities)})

        # ── Stage 9: Vault tokenization ──────────────────────────────────────
        value_to_token, token_to_entity = build_token_map(all_entities)
        protected_prompt = apply_tokens(prompt, value_to_token)

        ctx.vault = {
            "agent":              "Vault",
            "role":               "Data Leakage Guard",
            "policy":             "mask_before_egress",
            "entity_count":       len(all_entities),
            "token_count":        len(token_to_entity),
            "coverage":           sorted({item.get("type", "OTHER") for item in all_entities}),
            "llm_input_is_vaulted": True,
            "timestamp":          datetime.datetime.utcnow().isoformat(),
        }

        token_map_list = [
            {
                "token":          token,
                "original_value": info["original_value"],
                "type":           info["type"],
                "layer":          info["layer"],
            }
            for token, info in token_to_entity.items()
        ]

        _emit(socketio, "pipeline:tokenization_complete", {
            "session_id":      session_id,
            "token_map":       token_map_list,
            "protected_prompt": protected_prompt,
        })
        _log_audit(db, session_id, "tokenization_complete", {
            "token_count": len(token_map_list),
        })

        # Persist token map to DB
        for token, info in token_to_entity.items():
            db.add(TokenMap(
                session_id=session_id,
                token=token,
                original_value=info["original_value"],
                entity_type=info["type"],
                detection_layer=info["layer"],
            ))
        db.commit()

        _emit(socketio, "governance:vault", ctx.vault)
        _log_audit(db, session_id, "vault_data_guard", ctx.vault)

        # ── Stage 10: Send vaulted prompt to LLM ─────────────────────────────
        _emit(socketio, "pipeline:sent_to_llm", {
            "session_id":      session_id,
            "protected_prompt": protected_prompt,
        })
        _log_audit(db, session_id, "sent_to_llm", {"protected_prompt": protected_prompt})

        raw_response = _call_gemini(protected_prompt)

        # ── Stage 11: Raw LLM response ────────────────────────────────────────
        _emit(socketio, "pipeline:raw_response", {
            "session_id": session_id,
            "raw_response": raw_response,
        })
        _log_audit(db, session_id, "raw_response_received", {"raw_response": raw_response})

        # ── Stage 12: Token restoration ───────────────────────────────────────
        _emit(socketio, "pipeline:restoration_started", {
            "session_id": session_id,
            "token_map":  token_map_list,
        })

        final_response, restoration_steps = restore(raw_response, token_to_entity)
        ctx.forge  = forge.evaluate(raw_response, final_response, list(token_to_entity.keys()))
        ctx.lens   = lens.capture(
            ctx,
            phase="complete",
            prompt_chars=len(prompt),
            protected_prompt_chars=len(protected_prompt),
            raw_response_chars=len(raw_response),
            final_response_chars=len(final_response),
        )
        ctx.compass = compass.evidence(ctx)

        _emit(socketio, "pipeline:final_response", {
            "session_id":        session_id,
            "final_response":    final_response,
            "restoration_steps": restoration_steps,
        })
        _emit(socketio, "governance:lens",    ctx.lens)
        _emit(socketio, "governance:forge",   ctx.forge)
        _emit(socketio, "governance:compass", ctx.compass)
        _log_audit(db, session_id, "lens_observability",          ctx.lens)
        _log_audit(db, session_id, "forge_quality_gate",          ctx.forge)
        _log_audit(db, session_id, "compass_compliance_evidence", ctx.compass)

        # ── Stage 13: Persist final state ────────────────────────────────────
        session.protected_prompt = protected_prompt
        session.raw_response     = raw_response
        session.final_response   = final_response
        session.entity_count     = len(all_entities)
        session.token_count      = len(token_map_list)
        session.status           = "complete"
        db.commit()

        _emit(socketio, "pipeline:audit_saved", {
            "session_id": session_id,
            "timestamp":  datetime.datetime.utcnow().isoformat(),
        })
        _log_audit(db, session_id, "audit_saved", {"status": "complete"})

        return {
            "session_id":        session_id,
            "original_prompt":   prompt,
            "protected_prompt":  protected_prompt,
            "raw_response":      raw_response,
            "final_response":    final_response,
            "entities":          all_entities,
            "token_map":         token_map_list,
            "governance":        _governance_summary(ctx),
            "restoration_steps": restoration_steps,
        }

    except Exception as e:
        try:
            session.status = "error"
            db.commit()
        except Exception:
            pass
        _emit(socketio, "pipeline:error", {"error": str(e)})
        raise
    finally:
        db.close()


# ── Gemini integration ────────────────────────────────────────────────────────

def _call_gemini(protected_prompt: str) -> str:
    """Send the protected (vaulted) prompt to Gemini and return the text response."""
    if not GEMINI_API_KEY or GEMINI_API_KEY in ("", "your_gemini_api_key_here"):
        # Return a simulated mock response to allow UI testing without rate limits
        return (
            "This is a simulated AI response (Offline Mode). "
            "I have received your request and processed it securely. "
            f"Here is a summary of the data provided: {protected_prompt[:150]}..."
        )

    try:
        client = genai.Client(api_key=GEMINI_API_KEY)
        candidates = [GEMINI_MODEL, *GEMINI_FALLBACK_MODELS]
        last_error: Optional[Exception] = None

        for model_name in candidates:
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=protected_prompt,
                )
                text = getattr(response, "text", None) or ""
                if text.strip():
                    return text
                last_error = RuntimeError(f"{model_name} returned an empty response")
            except Exception as exc:
                last_error = exc
                if not _is_retryable_gemini_error(exc):
                    break  # Hard error — no point retrying with other models

        if last_error:
            raise last_error
        raise RuntimeError("Gemini request failed without a captured error.")

    except Exception as exc:
        # Surface the error clearly rather than silently returning a fake message
        error_str = str(exc)
        return (
            f"[Anaxion] LLM call failed: {error_str[:200]}. "
            "Check your GEMINI_API_KEY and network connectivity."
        )


def _is_retryable_gemini_error(exc: Exception) -> bool:
    message = f"{type(exc).__name__} {exc}".lower()
    retry_markers = [
        "503", "unavailable", "high demand", "temporarily",
        "rate limit", "429", "deadline exceeded", "timeout",
        "resource exhausted",
    ]
    return any(marker in message for marker in retry_markers)


# ── Governance summary helper ─────────────────────────────────────────────────

def _governance_summary(ctx: GovernanceContext) -> Dict[str, Any]:
    return {
        "sentinel": ctx.sentinel,
        "shield":   ctx.shield,
        "vault":    ctx.vault,
        "lens":     ctx.lens,
        "forge":    ctx.forge,
        "compass": {
            "agent":      ctx.compass.get("agent"),
            "frameworks": ctx.compass.get("frameworks", []),
            "controls":   ctx.compass.get("controls", []),
        },
    }

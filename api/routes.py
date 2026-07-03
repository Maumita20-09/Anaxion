"""
REST API routes.
All heavy pipeline work runs in a background thread so SocketIO
can stream events while the HTTP response stays snappy.
"""
import json
import threading
import datetime
import psutil

from flask import Blueprint, request, jsonify, current_app
from db.database import get_db_session
from db.models import Session as SessionModel, AuditLog, Feedback

routes_bp = Blueprint("routes", __name__)


# ── Helpers ──────────────────────────────────────────────────────────────────

def _get_socketio():
    return current_app._get_current_object()._socketio


def _run_pipeline_async(prompt: str, app, socketio, session_id: int | None = None):
    """Spawn the pipeline in a background thread with app context."""
    from core.pipeline import run_pipeline
    with app.app_context():
        try:
            run_pipeline(prompt, socketio, session_id=session_id)
        except Exception as e:
            if socketio:
                socketio.emit("pipeline:error", {"error": str(e)})


# ── Routes ───────────────────────────────────────────────────────────────────

@routes_bp.post("/api/submit")
def submit_prompt():
    data = request.get_json(silent=True) or {}
    prompt = (data.get("prompt") or "").strip()
    if not prompt:
        return jsonify({"error": "prompt is required"}), 400

    app = current_app._get_current_object()
    socketio = _get_socketio()
    db = get_db_session()
    try:
        session = SessionModel(original_prompt=prompt, status="processing")
        db.add(session)
        db.commit()
        db.refresh(session)
        session_id = session.id
    finally:
        db.close()

    thread = threading.Thread(
        target=_run_pipeline_async,
        args=(prompt, app, socketio, session_id),
        daemon=True,
    )
    thread.start()

    return jsonify({
        "status": "processing",
        "message": "Pipeline started",
        "session_id": session_id,
    }), 202


@routes_bp.get("/api/history")
def get_history():
    db = get_db_session()
    try:
        sessions = (
            db.query(SessionModel)
            .order_by(SessionModel.created_at.desc())
            .limit(50)
            .all()
        )
        return jsonify([s.to_dict() for s in sessions])
    finally:
        db.close()


@routes_bp.get("/api/session/<int:session_id>")
def get_session(session_id: int):
    db = get_db_session()
    try:
        session = db.query(SessionModel).filter_by(id=session_id).first()
        if not session:
            return jsonify({"error": "Session not found"}), 404

        token_maps = [tm.to_dict() for tm in session.token_maps]
        audit_logs = [al.to_dict() for al in session.audit_logs]

        result = session.to_dict()
        result["token_maps"] = token_maps
        result["audit_logs"] = audit_logs
        return jsonify(result)
    finally:
        db.close()


@routes_bp.get("/api/audit")
def get_audit():
    db = get_db_session()
    try:
        limit = int(request.args.get("limit", 100))
        logs = (
            db.query(AuditLog)
            .order_by(AuditLog.created_at.desc())
            .limit(limit)
            .all()
        )
        return jsonify([log.to_dict() for log in logs])
    finally:
        db.close()


@routes_bp.post("/api/feedback")
def store_feedback():
    data = request.get_json(silent=True) or {}
    session_id = data.get("session_id")
    feedback_type = data.get("feedback_type", "correct")
    missed_text = (data.get("missed_text") or "").strip()
    entity_type = (data.get("entity_type") or "OTHER").strip().upper()

    if not session_id:
        return jsonify({"error": "session_id is required"}), 400

    db = get_db_session()
    try:
        fb = Feedback(
            session_id=session_id,
            feedback_type=feedback_type,
            missed_text=missed_text if feedback_type == "missed" else None,
            entity_type=entity_type if feedback_type == "missed" else None,
            created_at=datetime.datetime.utcnow(),
        )
        db.add(fb)
        db.commit()
        db.refresh(fb)

        # Append to feedback_data.json
        if feedback_type == "missed" and missed_text:
            _append_feedback_json(missed_text, entity_type)

        socketio = _get_socketio()
        socketio.emit("feedback:stored", {"feedback_id": fb.id, "type": feedback_type})

        return jsonify({"status": "ok", "feedback_id": fb.id})
    finally:
        db.close()


@routes_bp.post("/api/retrain")
def retrain_model():
    socketio = _get_socketio()

    try:
        from ml.trainer import retrain
        metrics = retrain()
        socketio.emit("model:retrain_complete", metrics)
        return jsonify({"status": "complete", "metrics": metrics})
    except Exception as e:
        error = {"error": str(e)}
        socketio.emit("model:retrain_error", error)
        return jsonify(error), 500


@routes_bp.get("/api/metrics")
def system_metrics():
    """Live system metrics for the dashboard header."""
    cpu = psutil.cpu_percent(interval=0.1)
    mem = psutil.virtual_memory()
    return jsonify({
        "cpu_percent": cpu,
        "memory_percent": mem.percent,
        "memory_used_gb": round(mem.used / 1e9, 2),
        "memory_total_gb": round(mem.total / 1e9, 2),
    })


@routes_bp.get("/api/stats")
def get_stats():
    db = get_db_session()
    try:
        total_sessions = db.query(SessionModel).count()
        complete_sessions = db.query(SessionModel).filter_by(status="complete").count()
        total_feedbacks = db.query(Feedback).count()
        total_logs = db.query(AuditLog).count()
        return jsonify({
            "total_sessions": total_sessions,
            "complete_sessions": complete_sessions,
            "total_feedbacks": total_feedbacks,
            "total_audit_logs": total_logs,
        })
    finally:
        db.close()


# ── Internal helpers ─────────────────────────────────────────────────────────

def _append_feedback_json(missed_text: str, entity_type: str):
    from config import FEEDBACK_FILE
    import os
    try:
        if os.path.exists(FEEDBACK_FILE):
            with open(FEEDBACK_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
        else:
            data = []
        data.append({
            "missed_text": missed_text,
            "entity_type": entity_type,
            "timestamp": datetime.datetime.utcnow().isoformat(),
        })
        with open(FEEDBACK_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception:
        pass

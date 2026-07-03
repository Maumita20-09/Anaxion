"""
Flask + Flask-SocketIO application entry point.
Uses threading async_mode for cross-platform compatibility (Windows + macOS).
"""
from flask import Flask, send_from_directory
from flask_socketio import SocketIO
from flask_cors import CORS

from config import SECRET_KEY
from db.database import init_db
from api.routes import routes_bp

import os

from werkzeug.middleware.proxy_fix import ProxyFix

# ── App factory ───────────────────────────────────────────────────────────────
app = Flask(__name__, static_folder="static", static_url_path="")
app.secret_key = SECRET_KEY

# Cloudflare / Reverse Proxy support
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

CORS(app, resources={r"/api/*": {"origins": "*"}})

socketio = SocketIO(
    app,
    cors_allowed_origins="*",
    async_mode="threading",
    logger=False,
    engineio_logger=False,
)

# Store socketio on app for access in routes
app._socketio = socketio

# ── Blueprints ────────────────────────────────────────────────────────────────
app.register_blueprint(routes_bp)


@app.after_request
def add_no_cache_headers(response):
    """Prevent aggressive caching of the local app shell and assets."""
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response

# ── Static / SPA fallback ─────────────────────────────────────────────────────
@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.get("/latest")
def latest():
    return send_from_directory(app.static_folder, "index.html")

# ── SocketIO connection events ────────────────────────────────────────────────
@socketio.on("connect")
def on_connect():
    print("[WS] Client connected")

@socketio.on("disconnect")
def on_disconnect():
    print("[WS] Client disconnected")

# ── Startup ───────────────────────────────────────────────────────────────────
def bootstrap():
    """Initialise DB and pre-warm heavy ML models."""
    init_db()
    print("[OK] Database initialised")

    # Pre-warm spaCy
    try:
        from core.detector.spacy_detector import _get_nlp
        _get_nlp()
        print("[OK] spaCy model loaded")
    except Exception as e:
        print(f"[!] spaCy warm-up failed: {e}")

    # Pre-warm sentence-transformer
    try:
        from core.detector.semantic_detector import _get_model
        _get_model()
        print("[OK] Sentence-transformer loaded")
    except Exception as e:
        print(f"[!] Sentence-transformer warm-up failed: {e}")

    # Pre-warm ML classifier
    try:
        from ml.classifier import _get_pipeline
        _get_pipeline()
        print("[OK] ML classifier ready")
    except Exception as e:
        print(f"[!] ML classifier warm-up failed: {e}")

    # Pre-warm Shield policy classifier
    try:
        from ml.shield_classifier import _get_pipeline as _get_shield_pipeline
        _get_shield_pipeline()
        print("[OK] Shield policy classifier ready")
    except Exception as e:
        print(f"[!] Shield policy classifier warm-up failed: {e}")


if __name__ == "__main__":
    bootstrap()
    print("\n[OK] Anaxion AI Governance Gateway running at http://localhost:5000\n")
    socketio.run(app, host="0.0.0.0", port=5000, debug=False, use_reloader=False, allow_unsafe_werkzeug=True)

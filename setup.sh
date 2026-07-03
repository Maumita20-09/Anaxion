#!/usr/bin/env bash
# ════════════════════════════════════════════════════════════════════════════
# Anaxion AI Governance Gateway — macOS / Linux Setup Script
# ════════════════════════════════════════════════════════════════════════════
# Usage: bash setup.sh
# Requires: Python 3.10 or later
# ════════════════════════════════════════════════════════════════════════════

set -e  # Exit immediately on any error

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$SCRIPT_DIR/venv"

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "  Anaxion AI Governance Gateway — Setup"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""

# ── Check Python version ─────────────────────────────────────────────────────
if ! command -v python3 &>/dev/null; then
    echo "[ERROR] python3 not found. Please install Python 3.10 or later."
    exit 1
fi

PYTHON_VERSION=$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
PYTHON_MAJOR=$(python3 -c 'import sys; print(sys.version_info.major)')
PYTHON_MINOR=$(python3 -c 'import sys; print(sys.version_info.minor)')

if [ "$PYTHON_MAJOR" -lt 3 ] || ([ "$PYTHON_MAJOR" -eq 3 ] && [ "$PYTHON_MINOR" -lt 10 ]); then
    echo "[ERROR] Python 3.10+ is required. Found: $PYTHON_VERSION"
    exit 1
fi

echo "[OK] Python $PYTHON_VERSION found"

# ── Create virtual environment ───────────────────────────────────────────────
if [ -d "$VENV_DIR" ]; then
    echo "[OK] Virtual environment already exists at ./venv"
else
    echo "[..] Creating virtual environment at ./venv"
    python3 -m venv "$VENV_DIR"
    echo "[OK] Virtual environment created"
fi

PYTHON="$VENV_DIR/bin/python"
PIP="$VENV_DIR/bin/pip"

# ── Upgrade pip ───────────────────────────────────────────────────────────────
echo "[..] Upgrading pip..."
"$PYTHON" -m pip install --upgrade pip --quiet

# ── Install requirements ──────────────────────────────────────────────────────
echo "[..] Installing Python requirements (this may take a few minutes)..."
"$PIP" install -r "$SCRIPT_DIR/requirements.txt" --quiet
echo "[OK] Requirements installed"

# ── Download spaCy language model ─────────────────────────────────────────────
echo "[..] Downloading spaCy English model (en_core_web_sm)..."
"$PYTHON" -m spacy download en_core_web_sm --quiet
echo "[OK] spaCy model ready"

# ── Copy .env if it doesn't exist ────────────────────────────────────────────
if [ ! -f "$SCRIPT_DIR/.env" ]; then
    if [ -f "$SCRIPT_DIR/.env.example" ]; then
        cp "$SCRIPT_DIR/.env.example" "$SCRIPT_DIR/.env"
        echo "[OK] Created .env from .env.example — please add your GEMINI_API_KEY"
    fi
else
    echo "[OK] .env already exists"
fi

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "  Setup complete!"
echo ""
echo "  Next steps:"
echo "  1. Edit .env and set your GEMINI_API_KEY"
echo "  2. Run the app:"
echo "       source venv/bin/activate"
echo "       python app.py"
echo "     or directly:"
echo "       ./venv/bin/python app.py"
echo "  3. Open http://localhost:5000"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""

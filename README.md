# Anaxion AI Governance Gateway

> **Real-time AI security, governance, and trust infrastructure for enterprise AI and LLM systems.**

Every prompt flows through a six-agent control plane before reaching any LLM — and sensitive data is always tokenized locally before egress.

```
User → Sentinel → Shield → Vault → LLM → Lens → Forge → Compass → Safe Output
```

---

## Table of Contents

1. [Overview](#overview)
2. [Agent Architecture](#agent-architecture)
3. [Prerequisites](#prerequisites)
4. [Setup](#setup)
   - [Windows](#windows)
   - [macOS / Linux](#macos--linux)
5. [Environment Variables (.env)](#environment-variables-env)
6. [Running the App](#running-the-app)
7. [Using the Dashboard](#using-the-dashboard)
8. [How the Pipeline Works](#how-the-pipeline-works)
9. [ML Model Management](#ml-model-management)
10. [Project Structure](#project-structure)
11. [Troubleshooting](#troubleshooting)

---

## Overview

Anaxion is a local AI governance gateway that sits in front of any LLM. It provides:

- **Prompt attack detection** (Shield) — blocks injection, jailbreaks, and unauthorized filter bypasses
- **Data leakage prevention** (Vault) — detects PII/sensitive data with regex, spaCy NER, and semantic AI, then tokenizes it before any LLM call
- **Reversible tokenization** — original values are restored in the final response
- **Observability & audit** (Lens, Compass) — immutable audit trail for every request
- **Quality gates** (Forge) — verifies all tokens were properly restored before delivery
- **Live dashboard** — real-time WebSocket pipeline visualization

---

## Agent Architecture

| # | Agent | Role | Function |
|---|-------|------|----------|
| 01 | **Sentinel** | AI Gateway | Central entry point, route selection, policy enforcement |
| 02 | **Shield** | Prompt Defense | Risk scoring for injection, jailbreaks, hacking, exfiltration |
| 03 | **Vault** | Data Leakage Guard | Regex + spaCy + semantic + ML detection → reversible tokenization |
| 04 | **Lens** | AI Observability | Per-call telemetry, traces, elapsed time recording |
| 05 | **Forge** | Eval & Quality | Output quality gate — verifies token restoration |
| 06 | **Compass** | Compliance Auditor | SOC 2, ISO 42001, EU AI Act evidence generation |

---

## Prerequisites

| Requirement | Version | Notes |
|-------------|---------|-------|
| Python | **3.10 – 3.12** | 3.13 not yet fully supported by all deps |
| pip | latest | Upgraded automatically by setup script |
| Internet | required on first run | Downloads spaCy model and sentence-transformer |
| Gemini API key | optional | From [Google AI Studio](https://aistudio.google.com/apikey) — app runs without it but LLM calls return a placeholder |

---

## Setup

> **Important:** All commands use the project-local `venv/` only. Your system Python is never modified.

### Windows

Open **PowerShell** in the project root and run:

```powershell
# If execution policy blocks scripts, run this first (one-time):
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser

# Run setup
.\setup.ps1
```

The script will:
1. Verify Python 3.10+ is in PATH
2. Create `venv/` inside the project folder
3. Install all Python requirements into `venv/`
4. Download the spaCy `en_core_web_sm` model into `venv/`
5. Copy `.env.example` → `.env` (if `.env` doesn't exist)

### macOS / Linux

Open **Terminal** in the project root and run:

```bash
bash setup.sh
```

The script performs the same steps as the Windows version.

---

## Environment Variables (.env)

After running setup, edit the `.env` file in the project root:

```ini
# ── Required ──────────────────────────────────────────────────────────────────

# Your Google Gemini API key (get one free at https://aistudio.google.com/apikey)
GEMINI_API_KEY=your_gemini_api_key_here


# ── Optional (defaults shown) ─────────────────────────────────────────────────

# Flask secret key — change this in production
SECRET_KEY=change-this-to-a-long-random-secret-in-production

# Flask environment
FLASK_ENV=development

# Database URL (SQLite default, no setup needed)
DATABASE_URL=sqlite:///anaxion.db

# Primary Gemini model (gemini-2.5-flash, gemini-2.0-flash, gemini-1.5-flash)
GEMINI_MODEL=gemini-2.5-flash

# Sentence-transformer model for semantic detection
SENTENCE_MODEL=all-MiniLM-L6-v2

# Semantic similarity threshold (0.0–1.0, higher = fewer detections)
SEMANTIC_THRESHOLD=0.72
```

> **The app works without `GEMINI_API_KEY`** — Vault tokenization, Shield, and all governance features still run. LLM responses will show a placeholder until a valid key is set.

---

## Running the App

We provide two ways to run the app: a development server and a robust production server (Waitress). For deployments, always use the production server.

### Production (Recommended)

**Windows:**
```powershell
.\venv\Scripts\python.exe run_prod.py
```

**macOS / Linux:**
```bash
./venv/bin/python run_prod.py
```

### Development (Debug Mode)

**Windows:**
```powershell
.\venv\Scripts\python.exe app.py
```

**macOS / Linux:**
```bash
./venv/bin/python app.py
```

Then open **http://localhost:5000** in your browser.

**Expected startup output:**

```
[OK] Database initialised
[OK] spaCy model loaded
[OK] Sentence-transformer loaded
[OK] ML classifier ready
[OK] Shield policy classifier ready

[OK] Anaxion AI Governance Gateway running at http://0.0.0.0:5000 (Production/Waitress)
```

---

## Using the Dashboard

### Dashboard View
- **Submit Prompt**: Type or paste a prompt, then click **Run Governance Flow** (or press `Ctrl+Enter` / `Cmd+Enter`).
- **Live Pipeline Timeline**: Watches each stage light up in real time via WebSocket.
- **Panels**: See the original prompt → detected entities → token map → vaulted prompt → raw LLM response → restored final response.
- **Event Feed**: Timestamped log of every pipeline event.

### History View
- Browse all past sessions with entity/token counts and status badges.
- Click **View** to see full session detail including the complete token map.

### Audit Log View
- Immutable event log of every governance action across all sessions.
- Each entry shows event type, payload preview, and timestamp.

### ML Model View
- **Retrain Privacy Model**: Merges seed data + user feedback and retrains the scikit-learn entity classifier. Shows accuracy, precision, recall, and F1 score after training.
- Use the **Detection Correct / Missed Sensitive Data** feedback buttons on the final response panel to report missed detections — they feed into the next retraining.

---

## How the Pipeline Works

```
1. SENTINEL    Accepts the request, selects LLM route (gemini / local_fallback)
               based on prompt size. Records route metadata.

2. SHIELD      Scores the prompt for attack risk (0–100):
                 < 30  → Allow
                 30–54 → Monitor (logs warning, continues to Vault)
                 55–74 → Restrict (blocked, no LLM call)
                 ≥ 75  → Reject  (blocked, no LLM call)
               Detects: prompt injection, jailbreaks, hacking requests,
               authority-claim filter bypasses, internal data exfiltration.

3. VAULT       Three-layer local detection (no LLM involved):
                 Layer 1 — Regex: email, phone, IP, credit card, SSN, API key,
                            URL, date, IBAN, secrets
                 Layer 2 — spaCy NER: PERSON, ORG, GPE, LOC, FAC, DATE, MONEY
                 Layer 3 — Semantic: sentence-transformer similarity against
                            sensitive phrase templates
               + ML entity classifier (scikit-learn TF-IDF + SGDClassifier)
               → All detected entities are merged, deduplicated, and replaced
                 with reversible tokens like [EMAIL_001], [PERSON_002].

4. LLM CALL    Only the vaulted (tokenized) prompt is sent to Gemini.
               Raw PII never leaves the local machine.

5. RESTORATION Tokens in the LLM response are replaced back with original values.

6. LENS        Records telemetry: elapsed time, route, blocked status, char counts.

7. FORGE       Quality gate: verifies no tokens remain unrestored in the response.

8. COMPASS     Generates compliance evidence for SOC 2, ISO 42001, EU AI Act
               and writes it to the immutable audit log.
```

---

## ML Model Management

### Entity Classifier (Privacy Model)

- Trained on `data/seed_training.json` + any user feedback from `data/feedback_data.json`
- Model saved to `ml/model.pkl`
- Retrain via the **ML Model** tab or `POST /api/retrain`
- The model classifies detected entity spans into types: PERSON, EMAIL, PHONE, ADDRESS, ACCOUNT, PROJECT, COMPANY, API_KEY, SECRET, DATE, SSN, CREDIT_CARD, URL, IP_ADDRESS, OTHER

### Shield Classifier (Attack Intent Model)

- Trained on `data/shield_training.json`
- Model saved to `ml/shield_model.pkl`
- Binary classification: `allow` / `block`
- Acts as advisory signal (requires ≥75% confidence to influence the decision)
- Primary decisions are made by deterministic rule patterns

---

## Project Structure

```
Anaxion/
├── app.py                    # Flask + SocketIO entry point
├── config.py                 # Configuration (reads .env)
├── requirements.txt          # Python dependencies
├── setup.ps1                 # Windows setup script
├── setup.sh                  # macOS/Linux setup script
├── .env.example              # Environment variable template
├── .env                      # Your local config (not committed)
│
├── api/
│   ├── routes.py             # REST API endpoints
│   └── socket_events.py      # WebSocket event handlers
│
├── core/
│   ├── pipeline.py           # Main orchestrator (all 8 stages)
│   ├── governance.py         # Six governance agents
│   ├── tokenizer.py          # Entity dedup + token assignment
│   ├── restorer.py           # Token → value restoration
│   └── detector/
│       ├── regex_detector.py     # Layer 1: Regex patterns + Luhn validation
│       ├── spacy_detector.py     # Layer 2: spaCy NER
│       ├── semantic_detector.py  # Layer 3: Sentence-transformer similarity
│       └── llm_detector.py       # (Disabled — raw data never sent to LLM)
│
├── ml/
│   ├── classifier.py         # Entity type classifier (scikit-learn)
│   ├── shield_classifier.py  # Attack intent classifier (scikit-learn)
│   └── trainer.py            # Retraining engine with cross-validation
│
├── db/
│   ├── database.py           # SQLAlchemy engine + session factory
│   └── models.py             # Session, TokenMap, AuditLog, Feedback models
│
├── data/
│   ├── seed_training.json    # Entity classifier training data
│   ├── shield_training.json  # Shield classifier training data
│   └── feedback_data.json    # User-submitted corrections
│
└── static/
    ├── index.html
    ├── css/style.v2.css
    └── js/
        ├── pipeline.v2.js    # Timeline updater + shared utils (escHtml)
        ├── panels.v2.js      # Panel content updaters
        ├── app.v2.js         # Socket, submit, navigation, metrics
        ├── feedback.v2.js    # Feedback form
        └── history.v2.js     # History + audit log views
```

---

## Troubleshooting

### `ModuleNotFoundError: No module named 'spacy'` or similar
Run the setup script again. If using PowerShell: `.\setup.ps1`. On macOS: `bash setup.sh`.

### spaCy model not found (`en_core_web_sm`)
```powershell
# Windows
.\venv\Scripts\python.exe -m spacy download en_core_web_sm

# macOS / Linux
./venv/bin/python -m spacy download en_core_web_sm
```

### LLM response is a placeholder message
Set `GEMINI_API_KEY` in `.env`. Get a free key at https://aistudio.google.com/apikey.

### WebSocket shows "Connection Error" but API works
This is expected if your browser blocks WebSocket connections. The app automatically falls back to HTTP polling — all pipeline data will still appear, just with a slight delay.

### Shield is blocking legitimate prompts
Shield only blocks: prompt injection, jailbreaks, hacking instructions, authority-claim filter bypasses, and internal system data exfiltration. Normal business prompts (even those containing PII like names or emails) should always be **allowed** — Vault handles the data privacy concern. If you see a false positive, check:
- `data/shield_training.json` — add the prompt as an `"allow"` example
- Retrain via the ML Model tab

### Sensitive data not being detected
Use the **✗ Missed Sensitive Data** feedback button on the final response. Submit the missed text and its type. Then go to **ML Model → Retrain** to incorporate the feedback.

### `OSError: [Errno 48] Address already in use` (macOS)
Another process is using port 5000. On macOS, disable AirPlay Receiver: System Settings → General → AirDrop & Handoff → AirPlay Receiver → Off. Or change the port in `app.py`.

### Execution policy error on Windows PowerShell
```powershell
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
```

---

## License

Internal prototype. Aligned with [Anaxion.ai](https://anaxion.ai) platform vision.

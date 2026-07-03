# ════════════════════════════════════════════════════════════════════════════
# Anaxion AI Governance Gateway — Windows PowerShell Setup Script
# ════════════════════════════════════════════════════════════════════════════
# Usage: .\setup.ps1
# Requires: Python 3.10 or later (available in PATH)
# Run from the project root directory.
# ════════════════════════════════════════════════════════════════════════════

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$VenvDir   = Join-Path $ScriptDir "venv"

Write-Host ""
Write-Host "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━" -ForegroundColor Cyan
Write-Host "  Anaxion AI Governance Gateway — Setup" -ForegroundColor Cyan
Write-Host "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━" -ForegroundColor Cyan
Write-Host ""

# ── Check Python ──────────────────────────────────────────────────────────────
try {
    $pyVersion = & python --version 2>&1
    Write-Host "[OK] $pyVersion found" -ForegroundColor Green
} catch {
    Write-Host "[ERROR] Python not found in PATH. Install Python 3.10+ from https://python.org" -ForegroundColor Red
    exit 1
}

# Verify Python 3.10+
$pyMajor = & python -c "import sys; print(sys.version_info.major)"
$pyMinor = & python -c "import sys; print(sys.version_info.minor)"
if ([int]$pyMajor -lt 3 -or ([int]$pyMajor -eq 3 -and [int]$pyMinor -lt 10)) {
    Write-Host "[ERROR] Python 3.10+ required. Found Python $pyMajor.$pyMinor" -ForegroundColor Red
    exit 1
}

# ── Create virtual environment ────────────────────────────────────────────────
if (Test-Path $VenvDir) {
    Write-Host "[OK] Virtual environment already exists at .\venv" -ForegroundColor Green
} else {
    Write-Host "[..] Creating virtual environment at .\venv..."
    & python -m venv $VenvDir
    Write-Host "[OK] Virtual environment created" -ForegroundColor Green
}

$Python = Join-Path $VenvDir "Scripts\python.exe"
$Pip    = Join-Path $VenvDir "Scripts\pip.exe"

# ── Upgrade pip ───────────────────────────────────────────────────────────────
Write-Host "[..] Upgrading pip..."
& $Python -m pip install --upgrade pip --quiet

# ── Install requirements ──────────────────────────────────────────────────────
Write-Host "[..] Installing Python requirements (this may take a few minutes)..."
$ReqFile = Join-Path $ScriptDir "requirements.txt"
& $Pip install -r $ReqFile --quiet
Write-Host "[OK] Requirements installed" -ForegroundColor Green

# ── Download spaCy model ──────────────────────────────────────────────────────
Write-Host "[..] Installing spaCy English model (en_core_web_sm)..."
# Install via pip wheel (works even if the spacy CLI DLL is blocked by App Control)
& $Pip install "https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl" --quiet 2>&1 | Out-Null
if ($LASTEXITCODE -eq 0) {
    Write-Host "[OK] spaCy model (en_core_web_sm) installed" -ForegroundColor Green
} else {
    Write-Host "[!] spaCy model install failed (non-critical - fallback NER is active)" -ForegroundColor Yellow
}

# ── Copy .env if it doesn't exist ────────────────────────────────────────────
$EnvFile    = Join-Path $ScriptDir ".env"
$EnvExample = Join-Path $ScriptDir ".env.example"

if (-not (Test-Path $EnvFile)) {
    if (Test-Path $EnvExample) {
        Copy-Item $EnvExample $EnvFile
        Write-Host "[OK] Created .env from .env.example — please add your GEMINI_API_KEY" -ForegroundColor Yellow
    }
} else {
    Write-Host "[OK] .env already exists" -ForegroundColor Green
}

Write-Host ""
Write-Host "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━" -ForegroundColor Cyan
Write-Host "  Setup complete!" -ForegroundColor Green
Write-Host ""
Write-Host "  Next steps:" -ForegroundColor White
Write-Host "  1. Edit .env and set your GEMINI_API_KEY" -ForegroundColor White
Write-Host "  2. Run the app:" -ForegroundColor White
Write-Host "       .\venv\Scripts\python.exe app.py" -ForegroundColor Yellow
Write-Host "  3. Open http://localhost:5000" -ForegroundColor White
Write-Host "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━" -ForegroundColor Cyan
Write-Host ""

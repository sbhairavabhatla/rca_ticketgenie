# RCA-TicketGenie — One-shot environment setup
# Run once after cloning to create the venv and install all dependencies.
#
# Usage (run from repo root):
#   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
#   .\setup.ps1

$ErrorActionPreference = "Stop"

Write-Host ""
Write-Host "=== RCA-TicketGenie Setup ===" -ForegroundColor Cyan

# ── 1. Check Python ───────────────────────────────────────────
try {
    $pyVersion = & python --version 2>&1
    Write-Host "Python found: $pyVersion"
} catch {
    Write-Error "Python not found. Install Python 3.10+ and add it to PATH, then re-run."
    exit 1
}

# ── 2. Create virtual environment ────────────────────────────
if (Test-Path "rca\Scripts\Activate.ps1") {
    Write-Host "Virtual environment 'rca' already exists — skipping creation."
} else {
    Write-Host "Creating virtual environment 'rca'..."
    python -m venv rca
    Write-Host "Done."
}

# ── 3. Activate venv ─────────────────────────────────────────
Write-Host "Activating virtual environment..."
& ".\rca\Scripts\Activate.ps1"

# ── 4. Install dependencies ───────────────────────────────────
Write-Host "Upgrading pip..."
python -m pip install --upgrade pip --quiet

Write-Host "Installing requirements from backend\requirements.txt..."
pip install -r backend\requirements.txt

# ── 5. Set up .env ───────────────────────────────────────────
if (Test-Path "backend\.env") {
    Write-Host ".env already exists — skipping."
} else {
    Copy-Item "backend\.env.example" "backend\.env"
    Write-Host "Created backend\.env from .env.example" -ForegroundColor Yellow
    Write-Host "  >> Open backend\.env and fill in OPENAI_API_KEY (and Jira keys if needed)." -ForegroundColor Yellow
}

# ── Done ──────────────────────────────────────────────────────
Write-Host ""
Write-Host "=== Setup complete! ===" -ForegroundColor Green
Write-Host ""
Write-Host "Next steps:" -ForegroundColor Yellow
Write-Host "  1. Edit backend\.env  — add your OPENAI_API_KEY"
Write-Host "  2. Activate the venv  — .\rca\Scripts\Activate.ps1"
Write-Host "  3. Start the backend  — cd backend; uvicorn main:app --reload"
Write-Host "  4. Start the frontend — cd frontend; npm install; npm run dev"
Write-Host ""

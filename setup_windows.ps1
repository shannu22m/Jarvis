# JARVIS — One-Time Windows Setup Script
# Creates .venv (if missing), installs core dependencies, initializes SQLite,
# downloads wake-word models (if missing), and runs diagnostics.
# Does NOT enable automatic Windows startup or touch personal accounts.

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "=== JARVIS Windows Setup ===" -ForegroundColor Cyan

if (-not (Test-Path ".\.venv\Scripts\python.exe")) {
    Write-Host "Creating Python 3.12 virtual environment (.venv)..." -ForegroundColor Yellow
    py -3.12 -m venv .venv
} else {
    Write-Host "Existing .venv detected — reusing it." -ForegroundColor Green
}

Write-Host "Checking core dependencies..." -ForegroundColor Yellow
.\.venv\Scripts\python.exe -X utf8 -m pip install -r requirements.txt

if (-not (Test-Path ".\.env")) {
    Copy-Item ".\.env.example" ".\.env"
    Write-Host "Created .env from .env.example." -ForegroundColor Green
}

Write-Host "Initializing local SQLite database..." -ForegroundColor Yellow
.\.venv\Scripts\python.exe main.py --init-db

Write-Host "Verifying OpenWakeWord model cache..." -ForegroundColor Yellow
.\.venv\Scripts\python.exe scripts\download_wakeword_model.py --model hey_jarvis

Write-Host "Checking local Ollama model..." -ForegroundColor Yellow
if (Get-Command ollama -ErrorAction SilentlyContinue) {
    $models = ollama list
    if ($models -notmatch "llama3\.2:3b") {
        Write-Host "Recommended lightweight model not found. Run manually: ollama pull llama3.2:3b" -ForegroundColor Yellow
    } else {
        Write-Host "llama3.2:3b is available." -ForegroundColor Green
    }
} else {
    Write-Host "Ollama CLI not found. Install from https://ollama.com/" -ForegroundColor Yellow
}

Write-Host "Running system diagnostics..." -ForegroundColor Cyan
.\.venv\Scripts\python.exe check_system.py
Write-Host "`nSetup complete. Launch anytime with start_jarvis.bat" -ForegroundColor Green

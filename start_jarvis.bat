@echo off
title JARVIS Personal Operating System
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Virtual environment .venv not found.
    echo Run setup_windows.ps1 first to set up JARVIS.
    pause
    exit /b 1
)

echo Starting JARVIS...
".venv\Scripts\python.exe" main.py %*
if errorlevel 1 (
    echo.
    echo [WARN] JARVIS exited with an error. Run ".venv\Scripts\python.exe check_system.py" to diagnose.
    pause
)

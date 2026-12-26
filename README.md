# JARVIS — AI-Powered Voice-First Personal Operating System

**Just A Rather Very Intelligent System (JARVIS)** is a local, privacy-first desktop AI assistant for Windows. Say **"Hey Jarvis"** and it wakes up, greets **"Hey Shanmukha."**, listens via offline **Faster-Whisper**, reasons through a **LangGraph Master Agent** backed by local **Ollama** models, remembers context with **SQLite + ChromaDB**, and speaks back offline via **Piper TTS / pyttsx3**.

## Key Features
- **100% Free & Open-Source Core:** PySide6, OpenWakeWord, Silero VAD, Faster-Whisper, Piper TTS (`pyttsx3` offline fallback), Ollama, LangGraph, SQLite, ChromaDB, Sentence Transformers, PyMuPDF, python-docx, APScheduler, FastAPI, psutil.
- **Safety-First Automation:** Closing apps, typing text, sending emails, and WhatsApp drafts all require explicit user confirmation (fail-closed) via `security/permissions.py`.
- **13-Section Futuristic Dashboard:** Arc Reactor visualizer, Home, Voice Assistant, AI Agents, Memory Center, Task Manager, Document Manager (local RAG), Learning Center, Career Center, Finance Manager, Health Manager, Communication Center, System Monitor, and Settings.

## Quick Start
Run the one-click launcher (uses existing `.venv`, does not reinstall packages or re-download models):

```powershell
.\start_jarvis.bat
```

Or run diagnostics / manual commands:
```powershell
.\.venv\Scripts\python.exe check_system.py
.\.venv\Scripts\python.exe main.py --init-db
.\.venv\Scripts\python.exe main.py
```

Documentation: [docs/user_guide.md](docs/user_guide.md), [docs/architecture.md](docs/architecture.md), [docs/security.md](docs/security.md), [docs/google_oauth_setup.md](docs/google_oauth_setup.md), [docs/troubleshooting.md](docs/troubleshooting.md), and [FINAL_AUDIT_REPORT.md](FINAL_AUDIT_REPORT.md).

## Testing
```powershell
.\.venv\Scripts\python.exe -m pytest -v --tb=short
```
All tests run in isolated temporary SQLite, ChromaDB, and DPAPI storage (`tests/conftest.py`).

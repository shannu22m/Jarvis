# JARVIS — AI-Powered Voice-First Personal Operating System

**Just A Rather Very Intelligent System (JARVIS)** is a local, privacy-first desktop AI assistant for Windows. Say **"Hey Jarvis"** and it wakes up, greets **"Hey Shanmukha."**, listens via offline **Faster-Whisper**, reasons through a **LangGraph Master Agent** backed by local **Ollama** models, remembers context with **SQLite + ChromaDB**, and speaks back offline via **Piper TTS / pyttsx3**.

## Key Features
- **100% Free & Open-Source Core:** PySide6, OpenWakeWord, Silero VAD, Faster-Whisper, Piper TTS (`pyttsx3` offline fallback), Ollama, LangGraph, SQLite, ChromaDB, Sentence Transformers, PyMuPDF, python-docx, APScheduler, FastAPI, psutil.
- **Safety-First Automation:** Closing apps, typing text, sending emails, and WhatsApp drafts all require explicit user confirmation (fail-closed) via `security/permissions.py`.
- **13-Section Futuristic Dashboard:** Arc Reactor visualizer, Home, Voice Assistant, AI Agents, Memory Center, Task Manager, Document Manager (local RAG), Learning Center, Career Center, Finance Manager, Health Manager, Communication Center, System Monitor, and Settings.

## Quick Start
See [docs/user_guide.md](docs/user_guide.md) for complete setup instructions, [docs/architecture.md](docs/architecture.md) for the system design, and [PROJECT_STATUS.md](PROJECT_STATUS.md) for verified module status.

```powershell
.venv\Scripts\activate
pip install -r requirements.txt
python main.py --init-db
python main.py
```

## Testing
```powershell
pytest
```

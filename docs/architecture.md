# JARVIS — Architecture Documentation

## Overview
JARVIS (**Just A Rather Very Intelligent System**) is a local, voice-first AI Personal Operating System built with free and open-source software.

## Hardware Profile (This Workstation)
- **CPU:** 13th Gen Intel Core i7-1360P (16 logical processors)
- **RAM:** 15.7 GB
- **GPU:** Intel Iris Xe Graphics (integrated — CPU `int8` inference for Faster-Whisper)
- **Recommended Ollama Models:** `llama3.2:3b` (default, fast) and `qwen3:4b` (balanced reasoning), with `qwen2.5:7b` and `deepseek-r1:7b` also available locally.

## Actual Repository Layout
Existing working layout is preserved to maintain stable imports and tests:

```text
Jarvis/
├── main.py                      # Canonical root entry point
├── pyproject.toml               # Project metadata & pytest config
├── requirements.txt             # Core free/OSS dependencies
├── requirements-optional.txt    # Optional OCR, Playwright, Google OAuth extras
├── .env.example                 # Configuration template (no secrets)
├── config/
│   ├── constants.py             # Immutable paths, events, identity ("Hey Shanmukha.")
│   └── settings.py              # Pydantic centralized settings loaded from .env
├── core/
│   ├── event_bus.py             # Thread-safe pub/sub bus
│   ├── state_manager.py         # Operational FSM (IDLE, LISTENING, THINKING, ...)
│   ├── logger.py                # Loguru structured console + daily rotating file logs
│   └── exceptions.py            # Typed exception hierarchy
├── voice/
│   ├── microphone/audio_stream.py   # sounddevice capture + hot-plug recovery
│   ├── vad/silero_vad.py            # Silero VAD ONNX pre-filter (pass-through fallback)
│   ├── wakeword/detector.py         # OpenWakeWord ("hey_jarvis") detector
│   ├── stt/transcriber.py           # Faster-Whisper offline STT (normalized RMS VAD)
│   └── tts/synthesizer.py           # Local-first Piper TTS -> pyttsx3 offline fallback
├── ai/
│   ├── conversation.py          # Voice/text pipeline coordinator (multi-turn + interrupt)
│   ├── llm/client.py            # Local-only Ollama client with smart model resolution
│   ├── memory/store.py          # Dual memory: SQLite metadata + ChromaDB vectors
│   └── agents/
│       ├── master.py            # LangGraph StateGraph orchestrator
│       ├── learning.py          # Explanations, notes, quizzes, study plans
│       ├── career.py            # Resume/ATS, skill gaps, interview prep
│       ├── task.py              # Tasks & reminders (SQLite + APScheduler)
│       ├── document.py          # PDF/DOCX/TXT/OCR + local ChromaDB RAG
│       ├── automation.py        # Safety-gated desktop control (no shell=True)
│       ├── communication.py     # Gmail, Google Calendar, WhatsApp draft flows
│       ├── finance.py           # Local expense/income/budget tracking
│       └── health.py            # Local vitals/medicine logging
├── database/
│   ├── models.py                # SQLAlchemy ORM schema (9 tables)
│   └── session.py               # SQLite WAL engine + idempotent init_db()
├── backend/main.py              # Localhost FastAPI REST API
├── integrations/
│   ├── gmail_client.py          # Official Gmail API v1 (OAuth2, optional)
│   ├── google_calendar.py       # Official Google Calendar API v3 (OAuth2, optional)
│   ├── github_client.py         # Optional GitHub REST client
│   └── weather.py               # Optional OpenWeatherMap client
├── security/
│   ├── auth.py                  # PBKDF2 hashing, HS256 JWT, Fernet encryption
│   └── permissions.py           # Fail-closed confirmation gate for sensitive actions
├── modules/
│   ├── desktop_core/            # PySide6 QApplication, Tray, Popup, Windows lifecycle
│   └── dashboard/window.py      # Iron Man cyan/blue 13-section PySide6 dashboard
├── services/
│   ├── backend_server.py        # Background uvicorn launcher
│   └── monitor.py               # psutil system & JARVIS process monitor
├── scripts/
│   ├── run_jarvis.py            # Delegates to root main.py
│   ├── download_wakeword_model.py
│   └── test_wakeword.py
├── tests/unit/                  # Automated unit tests
└── docs/                        # Technical & user documentation
```

## Runtime Voice Flow
```text
Microphone → Silero VAD → OpenWakeWord ("Hey Jarvis")
  → Pause Detector (no self-trigger!)
  → Qt Signal → Popup + TTS ("Hey Shanmukha.")
  → ConversationEngine.run_conversation_turn()
      → Faster-Whisper STT (normalized RMS endpoint)
      → MasterAgent (LangGraph: load_context → classify_intent → execute_agent → finalize)
      → Specialized Agent / Ollama Local LLM
      → Piper / pyttsx3 TTS (interruptible)
      → Optional multi-turn follow-up
  → Resume Detector
```

## Safety Model
All sensitive operations (`close_app`, `send_email`, `send_message`, `delete_file`, `system_command`, `financial_action`) go through `security.permissions.permission_manager.require_approval(...)`, which:
- Shows a native Qt Yes/No dialog in desktop mode.
- **Fails closed (`False`)** if timed out or no handler/UI is attached.
- Avoids `shell=True` in `AutomationAgent`.

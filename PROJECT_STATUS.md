# JARVIS — Project Status

Updated: 2026-12-20

## Hardware Profile
- **CPU:** 13th Gen Intel Core i7-1360P (16 logical processors)
- **RAM:** 15.7 GB
- **GPU:** Intel Iris Xe Graphics (integrated — CPU `int8` inference for Faster-Whisper)
- **Local Ollama Models Verified:** `llama3.2:3b` (default, live-tested), `qwen3:4b`, `deepseek-r1:7b`, `qwen2.5:7b`, `llama3.2:latest`

## Phase Progress

| Phase | Scope | Status | Verified Output |
| :--- | :--- | :--- | :--- |
| **Phase 1 — Foundation** | `.gitignore`, `pyproject.toml`, config (`"Hey Shanmukha."`), `JarvisApp`, `SystemTray`, `JarvisPopup`, wake-word detector & downloader, single entry point | Complete | `test_core.py`, `test_lifecycle.py`, `test_wakeword.py` passed; mic devices enumerated |
| **Phase 2 — Voice Pipeline** | Fixed `int16` normalized RMS STT endpointing (`Faster-Whisper`), offline-first `Piper TTS` → `pyttsx3` fallback, `stop()` voice interruption, multi-turn conversation mode | Complete | `test_phase2_to_6.py` passed (RMS normalization, TTS fallback, stop event) |
| **Phase 3 — AI Intelligence** | Local-only Ollama client with installed-model fallback, LangGraph `StateGraph` `MasterAgent`, 8-domain + general routing | Complete | LangGraph compiled OK; live Ollama reply `JARVIS online.` (8.36s cold load on `llama3.2:3b`) |
| **Phase 4 — Memory** | SQLite WAL schema (9 tables) + ChromaDB + Sentence Transformers dual memory | Complete | `main.py --init-db` exited 0; `test_database.py` & `test_agents.py` passed |
| **Phase 5 — Specialized Agents** | Learning, Career, Task (`APScheduler`), Document (PDF/DOCX/TXT/OCR + ChromaDB RAG), Finance, Health | Complete | All 36 modules imported OK; `test_agents.py` & RAG helper tests passed |
| **Phase 6 — Automation & Integrations** | Safety-gated `AutomationAgent` (no `shell=True`), `PermissionManager` (fail-closed), `CommunicationAgent`, official optional Gmail & Google Calendar OAuth wrappers | Complete | Fail-closed permission & automation cancellation tests passed |
| **Phase 7 — Dashboard** | Iron Man cyan/blue 13-section PySide6 command center with animated Arc Reactor visualizer | Complete | `DashboardWindow` offscreen smoke test passed across all 13 sections |
| **Phase 8 — Integration & Docs** | FastAPI backend, `docs/{architecture,database_design,api_documentation,user_guide}.md`, `README.md`, `PROJECT_STATUS.md`, full pytest run | Complete | FastAPI `/` & `/api/v1/status` returned `200 OK`; **68 passed in `pytest`** |

## Key Fixes Applied
- Updated greeting & identity from `"Yes, Iron Man"` / `"Sir"` to `"Hey Shanmukha."` / `"Shanmukha"`.
- Fixed premature `detector.resume()` race condition in `modules/desktop_core/app.py`.
- Fixed idempotent shutdown, APScheduler `QTimer` guard, and naive-vs-aware SQLite reminder comparison in `modules/desktop_core/app.py`.
- Fixed `int16` RMS silence threshold bug in `voice/stt/transcriber.py`.
- Switched TTS to local-first **Piper TTS** with offline `pyttsx3` fallback and `stop()` interruption (`voice/tts/synthesizer.py`).
- Removed cloud Gemini dependency from core stack; enforced local Ollama (`ai/llm/client.py`, `requirements.txt`).
- Fixed inverted `--force` flag in `scripts/download_wakeword_model.py`.
- Added fail-closed `security/permissions.py` confirmation gates to `AutomationAgent` and `CommunicationAgent`, removing `shell=True`.
- Added local ChromaDB RAG chunking/indexing and `.docx` extraction to `ai/agents/document.py`.
- Upgraded dashboard to 13-section Iron Man cyan/blue PySide6 UI with animated Arc Reactor (`modules/dashboard/window.py`).

## Real Limitations & Next Optional Setup
- **Live microphone wake-word accuracy & real spoken STT/TTS round-trip** have not been acoustically tested in an interactive session — run `.venv\Scripts\python.exe scripts\test_wakeword.py` and `.venv\Scripts\python.exe main.py` to test live.
- **Piper neural voice model** (`.onnx` + `.json`) is not pre-downloaded; until placed in `models/piper/`, JARVIS automatically speaks offline using Windows SAPI5 (`pyttsx3`).
- **Gmail & Google Calendar** require internet access and your own free Google Cloud OAuth2 credentials (`config/gmail_credentials.json`, `config/google_credentials.json`).
- **WhatsApp** uses an approval-gated `wa.me` web draft fallback (no auto-sending).
- **Optional heavy extras** (`paddleocr`, `playwright`, Google API libs) are in `requirements-optional.txt`.

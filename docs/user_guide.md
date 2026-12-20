# JARVIS — Setup & User Guide

## Prerequisites
- Windows 10/11
- Python 3.12+
- [Ollama](https://ollama.com/) installed locally with at least one small quantized model:
  ```powershell
  ollama pull llama3.2:3b
  # Optional stronger model for 16GB RAM laptops:
  ollama pull qwen3:4b
  ```

## Installation
```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# Optional heavy extras (OCR, Playwright, Gmail/Calendar OAuth):
pip install -r requirements-optional.txt
```

## Configuration
Copy `.env.example` to `.env` and adjust settings if desired:
- `USER_NAME=Shanmukha`
- `GREETING_MESSAGE=Hey Shanmukha.`
- `OLLAMA_MODEL=llama3.2:3b`
- `TTS_ENGINE=piper` (falls back automatically to offline `pyttsx3` if no Piper model is placed under `models/piper/`)
- `REQUIRE_ACTION_CONFIRMATION=true`

### Optional Piper Voice Model
Download a free local ONNX voice (e.g. `en_US-lessac-medium.onnx` and its `.json` config) into `models/piper/`. If absent, JARVIS automatically speaks offline using Windows SAPI5 (`pyttsx3`).

### Optional Wake Word Model Pre-Download
```powershell
python scripts/download_wakeword_model.py
python scripts/test_wakeword.py --list-devices
```

### Optional Official Google Integrations (OAuth2)
- Google Calendar: place free OAuth2 client file at `config/google_credentials.json`.
- Gmail: place free OAuth2 client file at `config/gmail_credentials.json`.
- Never commit credentials or `.env` files.

## Running JARVIS
```powershell
python main.py --init-db   # Initialize SQLite tables
python main.py             # Launch tray app + wake word + dashboard backend
python main.py --debug     # Verbose debug logging
```

Right-click the **JARVIS** system tray icon to:
- **Open Dashboard** (13-section command center)
- **Mute / Unmute Microphone**
- **Stop Speaking** (interrupt active TTS)
- **Settings**
- **Quit JARVIS**

## Running Tests
```powershell
pytest
```

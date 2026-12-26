# JARVIS — Troubleshooting Guide

## Ollama Shows No Models / Connection Error
- Ensure Ollama is running (`ollama serve` or launch the Ollama desktop app).
- Verify installed models: `ollama list`.
- Pull the recommended lightweight model for 16 GB RAM CPU laptops:
  ```powershell
  ollama pull llama3.2:3b
  ```
- Optional reasoning model (only when enough free RAM is available): `ollama pull qwen3:4b`.

## FastAPI Returns `401 Unauthorized`
- All `/api/v1/*` routes require `Authorization: Bearer <token>`.
- Retrieve the active DPAPI-protected token locally inside Python:
  ```powershell
  .\.venv\Scripts\python.exe -c "from security.auth import get_api_token; print(get_api_token())"
  ```
- Only `GET /` and `GET /health` are unauthenticated liveness probes.

## Reminders Scheduled at Wrong Time
- JARVIS detects the Windows system timezone and defaults to `Asia/Kolkata` (`IST`, UTC+05:30).
- Confirm `USER_TIMEZONE=Asia/Kolkata` in `.env`.
- All timestamps are stored internally as UTC and displayed in local time.

## Microphone / Wake Word Issues
- List devices: `.\.venv\Scripts\python.exe scripts\test_wakeword.py --list-devices`.
- Test wake word live: `.\.venv\Scripts\python.exe scripts\test_wakeword.py`.
- If false triggers occur, raise `WAKE_WORD_THRESHOLD` (e.g., `0.6`).
- If STT cuts off too early/late, adjust `STT_SILENCE_THRESHOLD` or run user-initiated ambient calibration via `MicrophoneStream.calibrate_ambient_noise()`.

## Piper TTS Fallback to `pyttsx3`
- Confirm both files exist:
  - `models/piper/en_US-lessac-medium.onnx`
  - `models/piper/en_US-lessac-medium.onnx.json`
- Run `.\.venv\Scripts\python.exe check_system.py` to verify voice assets.

## Duplicate Instance Refused to Start
- JARVIS uses a Windows named mutex to prevent duplicate background listeners. Close the existing tray instance before launching another.

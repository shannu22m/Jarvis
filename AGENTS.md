# Repository Guidelines

## Project Structure

JARVIS is a local Windows desktop assistant. Start at `main.py` to trace application startup. The `voice/` package handles microphone input, wake-word detection, transcription, and speech synthesis. Agent routing, local model clients, and memory live in `ai/`.

Keep PySide6 desktop code in `modules/desktop_core/` and `modules/dashboard/`. Put FastAPI endpoints in `backend/`, persistence in `database/`, and external service clients in `integrations/`. Store UI resources in `assets/`, agent instructions in `prompts/`, and downloaded voice models in `models/`.

## Local Development

Use Python 3.12 or newer. Run these commands in PowerShell from the repository root.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -X utf8 -m pip install -r requirements.txt
python main.py --init-db
python main.py
```

The first three commands create and activate an isolated environment and install core dependencies. Initialize the local database before the first launch. For Google integrations, also run `python -X utf8 -m pip install -r requirements-optional.txt`. See `docs/user_guide.md` for model setup.

## Coding Style

Use four spaces per indentation level, `snake_case` for modules and functions, `PascalCase` for classes, and `UPPER_SNAKE_CASE` for constants. Add type hints to public functions. Follow nearby code for formatting. The project has no configured formatter or linter.

## Testing

Run `python -m pytest` for the full suite or `python -m pytest tests/unit/test_wakeword.py` for a focused check. Pytest discovers `unittest` cases and runs async tests automatically through `pytest-asyncio`.

Use `tests/unit/test_<feature>.py` and name tests `test_<behavior>`. Put cross-component checks in `tests/integration/`. Mock microphones, browser launches, and network calls in unit tests. No minimum coverage percentage is configured.

## Security and Configuration

Keep secrets, OAuth JSON files, and tokens out of Git. Document new settings in `.env.example` using placeholders. Route sensitive actions through `security/permissions.py` and test that missing or denied approval prevents execution.

## Commits and Pull Requests

Recent commits use plain-language summaries without mandatory prefixes. Use a short action-oriented subject such as `Fix wake-word pause handling`. In pull requests, describe the behavior change, link relevant issues, and list tests run. Include screenshots for dashboard changes and flag any untested hardware behavior.

"""
JARVIS — System Readiness & Diagnostic Utility
══════════════════════════════════════════════

Checks Python environment, dependencies, hardware, timezone, local Ollama
models, Piper voice model, OpenWakeWord assets, SQLite DB, audio devices,
DPAPI secret store, and optional Google OAuth configuration.

Does NOT record audio, download models, or touch personal accounts.

Usage:
    python scripts/diagnose_jarvis.py
"""

from __future__ import annotations

import importlib
import os
import platform
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _section(title: str) -> None:
    print(f"\n=== {title} ===")


def run_diagnostics() -> int:
    failures = 0

    _section("System & Environment")
    print(f"Python       : {sys.version.split()[0]} ({sys.executable})")
    print(f"OS           : {platform.platform()}")
    print(f"CPU cores    : {os.cpu_count()}")
    try:
        import psutil

        mem = psutil.virtual_memory()
        disk = psutil.disk_usage(str(ROOT))
        print(f"RAM          : {mem.total/1e9:.1f} GB total, {mem.available/1e9:.1f} GB available")
        print(f"Disk (root)  : {disk.free/1e9:.1f} GB free / {disk.total/1e9:.1f} GB total")
    except Exception as exc:
        print(f"psutil error : {exc}")
        failures += 1

    from core.timezone_utils import get_local_timezone, now_local

    print(f"Timezone     : {get_local_timezone()} (now: {now_local().strftime('%Y-%m-%d %H:%M:%S %Z')})")

    _section("Core Python Dependencies")
    deps = [
        "PySide6", "pydantic", "pydantic_settings", "sqlalchemy", "apscheduler",
        "ollama", "langgraph", "faster_whisper", "sounddevice", "numpy",
        "openwakeword", "onnxruntime", "piper", "pyttsx3", "chromadb",
        "sentence_transformers", "fitz", "docx", "fastapi", "uvicorn",
        "psutil", "cryptography", "loguru",
    ]
    missing = []
    for mod in deps:
        try:
            importlib.import_module(mod)
        except Exception:
            missing.append(mod)
    if missing:
        print(f"MISSING      : {', '.join(missing)}")
        failures += 1
    else:
        print(f"OK           : All {len(deps)} core packages importable")

    _section("Local AI (Ollama)")
    from ai.llm.client import llm

    models = llm.list_models()
    if models:
        print(f"Ollama       : REACHABLE ({len(models)} model(s)): {', '.join(models)}")
        print(f"Active model : {llm._ollama.resolve_model()}")
    else:
        print("Ollama       : UNAVAILABLE or NO MODELS pulled (run: ollama pull llama3.2:3b)")
        failures += 1

    _section("Local Voice Assets")
    from config.settings import settings

    piper_onnx = ROOT / settings.piper_model_path
    piper_json = Path(str(piper_onnx) + ".json")
    print(f"Piper ONNX   : {'OK' if piper_onnx.exists() else 'MISSING'} ({piper_onnx})")
    print(f"Piper JSON   : {'OK' if piper_json.exists() else 'MISSING'} ({piper_json})")

    try:
        import openwakeword

        oww_dir = Path(openwakeword.__file__).parent / "resources" / "models"
        jarvis_onnx = list(oww_dir.glob("*hey_jarvis*.onnx"))
        vad_onnx = oww_dir / "silero_vad.onnx"
        print(f"OpenWakeWord : {'OK (' + jarvis_onnx[0].name + ')' if jarvis_onnx else 'MISSING'}")
        print(f"Silero VAD   : {'OK' if vad_onnx.exists() else 'MISSING'}")
    except Exception as exc:
        print(f"OpenWakeWord : ERROR ({exc})")
        failures += 1

    _section("Audio Devices")
    try:
        import sounddevice as sd

        devs = sd.query_devices()
        inputs = [d["name"] for d in devs if d["max_input_channels"] > 0]
        outputs = [d["name"] for d in devs if d["max_output_channels"] > 0]
        print(f"Input devices  : {len(inputs)}")
        print(f"Output devices : {len(outputs)}")
    except Exception as exc:
        print(f"Audio query error: {exc}")

    _section("Database & Security")
    from database.session import get_db_path
    from security.secrets_store import using_dpapi

    db_path = get_db_path()
    print(f"SQLite DB    : {'EXISTS' if db_path.exists() else 'NOT INITIALIZED'} ({db_path})")
    print(f"DPAPI store  : {'ACTIVE (Windows user-bound)' if using_dpapi() else 'fallback local file'}")

    _section("Optional Google OAuth Integrations")
    from integrations.gmail_client import gmail_client
    from integrations.google_calendar import google_calendar

    g_stat = gmail_client.get_status()
    c_stat = google_calendar.get_status()
    print(f"Gmail        : creds={'yes' if g_stat['credentials_present'] else 'no'}, connected={g_stat['connected']}, readonly={g_stat['readonly_only']}")
    print(f"Calendar     : creds={'yes' if c_stat['credentials_present'] else 'no'}, connected={c_stat['connected']}, readonly={c_stat['readonly_only']}")

    print(f"\nDiagnostics completed with {failures} blocking issue(s).")
    return failures


if __name__ == "__main__":
    sys.exit(0 if run_diagnostics() == 0 else 1)

"""
voice — JARVIS voice pipeline package.

Sub-packages:
    microphone  — Raw PCM capture (MicrophoneStream).
    vad         — Voice Activity Detection (SileroVAD).
    wakeword    — Wake word detection (WakeWordDetector).
    stt         — Speech-to-text transcription (Transcriber).
    tts         — Text-to-speech synthesis (EdgeTTSSynthesizer).

Top-level convenience imports::

    from voice import WakeWordDetector, MicrophoneStream, SileroVAD
"""

from __future__ import annotations

# Lazy imports: only resolve when the name is actually accessed.
# This prevents a missing optional dependency (e.g. torch for SileroVAD)
# from crashing any code that merely imports the `voice` package.

_EXPORTS: dict[str, str] = {
    "MicrophoneStream": "voice.microphone.audio_stream",
    "SileroVAD":        "voice.vad.silero_vad",
    "WakeWordDetector": "voice.wakeword.detector",
}

__all__ = list(_EXPORTS)


def __getattr__(name: str):
    if name in _EXPORTS:
        import importlib
        module = importlib.import_module(_EXPORTS[name])
        return getattr(module, name)
    raise AttributeError(f"module 'voice' has no attribute {name!r}")

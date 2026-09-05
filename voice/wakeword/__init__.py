"""
voice.wakeword — Wake word detection sub-package.

Exports:
    WakeWordDetector — OpenWakeWord + Silero VAD pipeline.
    DetectorStats    — Live statistics dataclass.
"""

from __future__ import annotations


def __getattr__(name: str):
    if name in ("WakeWordDetector", "DetectorStats"):
        from voice.wakeword.detector import WakeWordDetector, DetectorStats
        if name == "WakeWordDetector":
            return WakeWordDetector
        return DetectorStats
    raise AttributeError(f"module 'voice.wakeword' has no attribute {name!r}")


__all__ = ["WakeWordDetector", "DetectorStats"]

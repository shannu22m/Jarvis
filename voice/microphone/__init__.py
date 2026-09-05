"""
voice.microphone — Microphone capture sub-package.

Exports:
    MicrophoneStream — sounddevice-backed PCM audio queue.
"""

from __future__ import annotations


def __getattr__(name: str):
    if name == "MicrophoneStream":
        from voice.microphone.audio_stream import MicrophoneStream
        return MicrophoneStream
    raise AttributeError(f"module 'voice.microphone' has no attribute {name!r}")


__all__ = ["MicrophoneStream"]

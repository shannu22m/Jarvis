"""
voice.vad — Voice Activity Detection sub-package.

Exports:
    SileroVAD — Silero-based speech / silence classifier.
"""

from voice.vad.silero_vad import SileroVAD

__all__ = ["SileroVAD"]

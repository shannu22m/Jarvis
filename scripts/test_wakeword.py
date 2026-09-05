"""
JARVIS — Wake Word Live Diagnostic
═══════════════════════════════════

Runs the full wake-word pipeline end-to-end and prints live confidence
scores to the terminal.  Useful during first setup to verify:

  - The microphone is recognised by sounddevice
  - OpenWakeWord loads and runs inference
  - Silero VAD correctly filters silent frames
  - The score rises when you say the wake word

Usage::

    python scripts/test_wakeword.py
    python scripts/test_wakeword.py --model hey_jarvis --threshold 0.5 --no-vad
    python scripts/test_wakeword.py --list-devices

Options:
    --model MODEL       Wake word model name (default: from config)
    --threshold FLOAT   Detection threshold 0.0–1.0 (default: from config)
    --no-vad            Disable Silero VAD (pass all frames to OpenWakeWord)
    --device INDEX      Microphone device index (default: system default)
    --list-devices      Print available input devices and exit
    --duration SECS     Stop after N seconds (default: run until Ctrl-C)
"""

from __future__ import annotations

import argparse
import signal
import sys
import time
from pathlib import Path

# Ensure UTF-8 output on Windows terminals (avoids cp1252 encode errors)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))


# ── ANSI colour helpers ───────────────────────────────────────────────────────

_RESET = "\033[0m"
_GREEN = "\033[92m"
_CYAN  = "\033[96m"
_YELLOW = "\033[93m"
_RED   = "\033[91m"
_BOLD  = "\033[1m"
_DIM   = "\033[2m"


def _bar(score: float, width: int = 40) -> str:
    """Render a terminal progress bar for the confidence score."""
    filled = int(score * width)
    bar = "█" * filled + "░" * (width - filled)
    color = _GREEN if score < 0.4 else (_YELLOW if score < 0.75 else _RED)
    return f"{color}{bar}{_RESET}"


def _list_devices() -> None:
    try:
        import sounddevice as sd  # type: ignore

        print(f"\n  {_BOLD}Available input devices:{_RESET}\n")
        for i, dev in enumerate(sd.query_devices()):
            if dev["max_input_channels"] > 0:
                print(f"  [{i:2d}]  {dev['name']}")
        print()
    except ImportError:
        print("  ERROR: sounddevice not installed. Run: pip install sounddevice", file=sys.stderr)
        sys.exit(1)


# ── Core test loop ────────────────────────────────────────────────────────────

def run_test(
    model_name: str,
    threshold: float,
    use_vad: bool,
    device_index: int | None,
    duration: float | None,
) -> None:
    import numpy as np

    print(
        f"\n  {_BOLD}JARVIS — Wake Word Diagnostics{_RESET}\n"
        f"  {'─' * 50}\n"
        f"  Model     : {_CYAN}{model_name}{_RESET}\n"
        f"  Threshold : {threshold:.2f}\n"
        f"  VAD       : {'enabled' if use_vad else 'disabled'}\n"
        f"  Device    : {device_index if device_index is not None else 'default'}\n"
        f"  {'─' * 50}\n"
        f"  Say  {_GREEN}{_BOLD}'{model_name}'{_RESET}  to trigger detection.\n"
        f"  Press  {_BOLD}Ctrl-C{_RESET}  to stop.\n"
    )

    # ── Load microphone ───────────────────────────────────────────────────────
    from voice.microphone.audio_stream import MicrophoneStream

    mic = MicrophoneStream(device_index=device_index)
    try:
        mic.start()
    except Exception as exc:
        print(f"\n  {_RED}✘  Microphone error: {exc}{_RESET}\n", file=sys.stderr)
        sys.exit(1)

    # ── Load VAD ──────────────────────────────────────────────────────────────
    vad = None
    if use_vad:
        from voice.vad.silero_vad import SileroVAD
        print(f"  {_DIM}Loading Silero VAD …{_RESET}", end=" ", flush=True)
        vad = SileroVAD()
        vad.load()
        if vad.available:
            print(f"{_GREEN}OK{_RESET}")
        else:
            print(f"{_YELLOW}unavailable (pass-through mode){_RESET}")

    # ── Load OpenWakeWord ─────────────────────────────────────────────────────
    print(f"  {_DIM}Loading OpenWakeWord model …{_RESET}", end=" ", flush=True)
    try:
        from openwakeword.model import Model  # type: ignore

        oww_model = Model(
            wakeword_models=[model_name],
            inference_framework="onnx",
        )
        print(f"{_GREEN}OK{_RESET}")
    except ImportError:
        print(f"\n  {_RED}✘  openwakeword not installed. Run: pip install openwakeword{_RESET}\n")
        mic.stop()
        sys.exit(1)
    except Exception as exc:
        print(f"\n  {_RED}✘  Failed to load model: {exc}{_RESET}\n")
        mic.stop()
        sys.exit(1)

    print(f"\n  {_DIM}{'─' * 50}{_RESET}")

    # ── Detection loop ────────────────────────────────────────────────────────
    running = True
    start_ts = time.monotonic()
    frames = 0
    detections = 0

    def _stop(*_) -> None:
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, _stop)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _stop)

    try:
        while running:
            if duration and (time.monotonic() - start_ts) > duration:
                break

            chunk = mic.read(timeout=0.1)
            if chunk is None:
                continue

            frames += 1

            # VAD gate
            is_speech = True
            if vad is not None and vad.available:
                is_speech = vad.is_speech(chunk)

            if not is_speech:
                # Show dim "silent" line
                print(
                    f"\r  {_DIM}[silent]  score=0.000  {_bar(0.0)}{_RESET}      ",
                    end="",
                    flush=True,
                )
                continue

            # OpenWakeWord inference
            try:
                predictions: dict = oww_model.predict(chunk)
                score = float(predictions.get(model_name, 0.0))
            except Exception as exc:
                print(f"\r  {_YELLOW}[WARN] prediction error: {exc}{_RESET}   ")
                continue

            if score >= threshold:
                detections += 1
                print(
                    f"\r  {_GREEN}{_BOLD}🎤  DETECTED!  "
                    f"score={score:.3f}  {_bar(score)}{_RESET}"
                )
                time.sleep(2.0)   # mini cooldown
                oww_model.reset()
                if vad:
                    vad.reset()
            else:
                print(
                    f"\r  score={score:.3f}  {_bar(score)}  "
                    f"{_DIM}frames={frames} detections={detections}{_RESET}      ",
                    end="",
                    flush=True,
                )

    finally:
        mic.stop()
        elapsed = time.monotonic() - start_ts
        print(
            f"\n\n  {'─' * 50}\n"
            f"  Stopped after {elapsed:.1f}s | "
            f"frames={frames} | detections={detections}\n"
        )


# ── CLI entry point ───────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="JARVIS wake word live diagnostic",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--model", default=None)
    parser.add_argument("--threshold", type=float, default=None)
    parser.add_argument("--no-vad", action="store_true")
    parser.add_argument("--device", type=int, default=None, dest="device_index")
    parser.add_argument("--list-devices", action="store_true")
    parser.add_argument("--duration", type=float, default=None)

    args = parser.parse_args()

    if args.list_devices:
        _list_devices()
        return

    # Resolve defaults from project config
    model_name = args.model
    threshold = args.threshold

    try:
        from config.constants import DEFAULT_WAKE_WORD, DEFAULT_WAKE_WORD_THRESHOLD, VAD_ENABLED

        if model_name is None:
            model_name = DEFAULT_WAKE_WORD
        if threshold is None:
            threshold = DEFAULT_WAKE_WORD_THRESHOLD
        use_vad = VAD_ENABLED and not args.no_vad
    except ImportError:
        model_name = model_name or "hey_jarvis"
        threshold = threshold or 0.5
        use_vad = not args.no_vad

    run_test(
        model_name=model_name,
        threshold=threshold,
        use_vad=use_vad,
        device_index=args.device_index,
        duration=args.duration,
    )


if __name__ == "__main__":
    main()

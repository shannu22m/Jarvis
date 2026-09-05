"""
JARVIS — Wake Word Model Pre-Downloader
═══════════════════════════════════════

Downloads the OpenWakeWord ONNX model weights and caches them locally so
that the first run of JARVIS works without internet access.

Usage::

    python scripts/download_wakeword_model.py
    python scripts/download_wakeword_model.py --model alexa --list

Options:
    --model MODEL   Name of the wake-word model to download (default: hey_jarvis)
    --list          List all available models and exit
    --force         Re-download even if the model is already cached
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Ensure UTF-8 output on Windows terminals (avoids cp1252 encode errors)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# Make sure the project root is on sys.path when run as a script
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))


def _banner() -> None:
    print(
        "\n"
        "  +=================================================+\n"
        "  |     JARVIS -- Wake Word Model Downloader        |\n"
        "  +=================================================+\n"
    )


def _list_models() -> None:
    """Print all available OpenWakeWord models."""
    try:
        import openwakeword  # type: ignore

        models = openwakeword.get_pretrained_model_paths()
        print("  Available models:\n")
        for m in sorted(models):
            print(f"    • {m}")
        print()
    except ImportError:
        _die("openwakeword is not installed. Run: pip install openwakeword")
    except Exception as exc:
        _die(f"Could not query available models: {exc}")


def _download(model_name: str, force: bool, output_dir: Path) -> None:
    """Download model weights and cache to *output_dir*."""
    output_dir.mkdir(parents=True, exist_ok=True)

    try:
        import openwakeword  # type: ignore
        from openwakeword import utils as oww_utils  # type: ignore
    except ImportError:
        _die("openwakeword is not installed. Run: pip install openwakeword")

    print(f"  Model     : {model_name}")
    print(f"  Cache dir : {output_dir}")
    print()

    # Check if already cached in the openwakeword models directory
    oww_models_dir = Path(openwakeword.__file__).parent / "resources" / "models"
    cached = list(oww_models_dir.glob(f"*{model_name}*.onnx"))
    if cached and not force:
        print(f"  OK  Model already cached at: {cached[0]}")
        print("      Use --force to re-download.\n")
        return

    print("  Downloading ... (this may take a few seconds)\n")
    try:
        oww_utils.download_models(model_names=[model_name])
        cached_after = list(oww_models_dir.glob(f"*{model_name}*.onnx"))
        if cached_after:
            print(f"  OK  Model '{model_name}' saved to: {cached_after[0]}")
        else:
            print(f"  OK  Model '{model_name}' downloaded successfully.")
    except Exception as exc:
        _die(f"Download failed: {exc}")

    print()


def _die(msg: str) -> None:
    print(f"\n  ✘  ERROR: {msg}\n", file=sys.stderr)
    sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Pre-download OpenWakeWord model weights for JARVIS.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--model",
        default=None,
        metavar="MODEL",
        help="Wake word model name (default: from config)",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List all available models and exit",
    )
    parser.add_argument(
        "--force",
        action="store_false",
        help="Re-download even if model is already cached",
    )

    args = parser.parse_args()
    _banner()

    if args.list:
        _list_models()
        return

    # Resolve model name from config if not supplied on CLI
    if args.model is None:
        try:
            from config.constants import DEFAULT_WAKE_WORD
            args.model = DEFAULT_WAKE_WORD
        except ImportError:
            args.model = "hey_jarvis"

    # Resolve cache directory from config
    try:
        from config.constants import WAKEWORD_MODELS_DIR
        cache_dir = WAKEWORD_MODELS_DIR
    except ImportError:
        cache_dir = _PROJECT_ROOT / "models" / "wakeword"

    _download(model_name=args.model, force=args.force, output_dir=cache_dir)
    print("  Done. JARVIS can now start without an internet connection.\n")


if __name__ == "__main__":
    main()

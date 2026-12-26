"""Root convenience wrapper for JARVIS system readiness check."""

from scripts.diagnose_jarvis import run_diagnostics
import sys

if __name__ == "__main__":
    sys.exit(0 if run_diagnostics() == 0 else 1)

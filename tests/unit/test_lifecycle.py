"""
Unit tests for Application Lifecycle and Directory Management.
"""

from pathlib import Path
import unittest

from modules.desktop_core.lifecycle import ensure_runtime_dirs
from config.constants import (
    CACHE_DIR,
    CHROMA_DIR,
    CONVERSATIONS_DIR,
    DB_DIR,
    LOGS_DIR,
    TEMP_DIR,
    UPLOADS_DIR,
)


class TestLifecycle(unittest.TestCase):
    """Test suite for runtime directory guarantees."""

    def test_ensure_runtime_dirs(self):
        ensure_runtime_dirs()
        for d in [LOGS_DIR, DB_DIR, CHROMA_DIR, UPLOADS_DIR, CACHE_DIR, TEMP_DIR, CONVERSATIONS_DIR]:
            self.assertTrue(d.exists(), f"Directory missing: {d}")
            self.assertTrue(d.is_dir(), f"Not a directory: {d}")


if __name__ == "__main__":
    unittest.main()

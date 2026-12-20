"""
Unit tests for Wake Word Detector logic and stats.
Uses mocking to avoid hardware microphone dependency.
"""

from unittest.mock import MagicMock, patch
import unittest

from voice.wakeword.detector import DetectorStats, WakeWordDetector
from core.state_manager import JarvisState, state_manager


class TestWakeWordDetector(unittest.TestCase):
    """Test suite for WakeWordDetector stats, pausing, and states."""

    def test_detector_stats_accumulation(self):
        stats = DetectorStats()
        self.assertEqual(stats.frames_processed, 0)
        self.assertEqual(stats.detections, 0)

        stats.frames_processed += 10
        stats.frames_passed_vad += 8
        stats.detections += 1
        stats.last_score = 0.85231

        d = stats.as_dict()
        self.assertEqual(d["frames_processed"], 10)
        self.assertEqual(d["frames_passed_vad"], 8)
        self.assertEqual(d["detections"], 1)
        self.assertEqual(d["last_score"], 0.8523)

        stats.reset()
        self.assertEqual(stats.frames_processed, 0)
        self.assertEqual(stats.last_score, 0.0)

    @patch("voice.wakeword.detector.MicrophoneStream")
    def test_pause_and_resume(self, mock_mic_cls):
        detector = WakeWordDetector()
        self.assertEqual(detector.status, "stopped")

        # Simulate running state
        detector._running = True
        self.assertEqual(detector.status, "running")

        detector.pause()
        self.assertEqual(detector.status, "paused")

        detector.resume()
        self.assertEqual(detector.status, "running")

    def test_state_gating_availability(self):
        """Ensure system availability correctly gates operations."""
        state_manager.set_state(JarvisState.IDLE)
        self.assertTrue(state_manager.is_available())

        state_manager.set_state(JarvisState.SPEAKING)
        self.assertFalse(state_manager.is_available())

        state_manager.set_state(JarvisState.THINKING)
        self.assertFalse(state_manager.is_available())

        state_manager.set_state(JarvisState.IDLE)
        self.assertTrue(state_manager.is_available())


if __name__ == "__main__":
    unittest.main()

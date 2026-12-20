"""
Unit & Integration Tests for JARVIS Phases 2–6:
  - STT normalized RMS calculation (regression test for int16 silence bug)
  - Offline-first TTS engine fallback and interruption
  - Local Ollama model resolution helper
  - LangGraph MasterAgent intent classification (incl. COMMUNICATION)
  - PermissionManager fail-closed & approval handler behavior
  - AutomationAgent safety gates (no closing/typing without confirmation)
  - DocumentAgent chunking & text extraction
  - CommunicationAgent confirmation gating & safe draft fallback
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest


class TestSTTRmsNormalization:
    def test_silence_int16_has_low_rms(self):
        from voice.stt.transcriber import compute_normalized_rms

        quiet = np.full(1280, 5, dtype=np.int16)
        rms = compute_normalized_rms(quiet)
        assert rms < 0.001

    def test_speech_int16_has_higher_rms(self):
        from voice.stt.transcriber import compute_normalized_rms

        loud = np.full(1280, 8000, dtype=np.int16)
        rms = compute_normalized_rms(loud)
        assert rms > 0.2

    def test_empty_chunk_is_zero(self):
        from voice.stt.transcriber import compute_normalized_rms

        assert compute_normalized_rms(np.array([], dtype=np.int16)) == 0.0


class TestTTSOfflineFirst:
    def test_piper_falls_back_to_pyttsx3_when_model_missing(self):
        from voice.tts.synthesizer import JarvisTTSSynthesizer

        synth = JarvisTTSSynthesizer(engine="piper", piper_model_path="models/piper/nonexistent.onnx")
        with patch.object(synth, "_speak_pyttsx3") as mock_fallback:
            synth.speak("Hey Shanmukha.")
            mock_fallback.assert_called_once_with("Hey Shanmukha.")

    def test_stop_sets_event(self):
        from voice.tts.synthesizer import JarvisTTSSynthesizer

        synth = JarvisTTSSynthesizer(engine="pyttsx3")
        synth.stop()
        assert synth._stop_event.is_set()


class TestOllamaModelResolution:
    def test_resolve_exact_or_fallback(self):
        from ai.llm.client import OllamaClient

        client = OllamaClient(model="llama3.2:3b")
        with patch.object(client, "list_models", return_value=["qwen3:4b", "llama3.2:3b"]):
            assert client.resolve_model() == "llama3.2:3b"

        with patch.object(client, "list_models", return_value=["qwen3:4b", "qwen2.5:7b"]):
            assert client.resolve_model() == "qwen3:4b"

    def test_offline_chat_returns_actionable_message(self):
        from ai.llm.client import LLMManager

        mgr = LLMManager()
        with patch.object(mgr._ollama, "chat", side_effect=ConnectionError("refused")):
            reply = mgr.chat("Hello")
            assert "Ollama" in reply


class TestMasterAgentRouting:
    def setup_method(self):
        from ai.agents.master import MasterAgent

        self.agent = MasterAgent(user_id=1)

    def test_communication_intent(self):
        assert self.agent._classify_intent("draft an email to my professor") == "COMMUNICATION"
        assert self.agent._classify_intent("check my gmail inbox") == "COMMUNICATION"
        assert self.agent._classify_intent("send a whatsapp message to Mom") == "COMMUNICATION"

    def test_existing_intents_preserved(self):
        assert self.agent._classify_intent("remind me to call mom at 5pm") == "TASK"
        assert self.agent._classify_intent("explain neural networks") == "LEARNING"
        assert self.agent._classify_intent("I spent 500 rupees on lunch") == "FINANCE"
        assert self.agent._classify_intent("I took my vitamins today") == "HEALTH"
        assert self.agent._classify_intent("review my resume") == "CAREER"
        assert self.agent._classify_intent("summarize this PDF") == "DOCUMENT"
        assert self.agent._classify_intent("open Chrome") == "AUTOMATION"
        assert self.agent._classify_intent("hello there") == "GENERAL"

    def test_routes_to_learning_agent_class(self):
        with patch("ai.agents.learning.LearningAgent.process", return_value="Mock study reply") as mock_proc:
            res = self.agent._route("LEARNING", "explain recursion", "", [], {})
            assert res == "Mock study reply"
            mock_proc.assert_called_once()


class TestPermissionsAndAutomationSafety:
    def test_permission_fails_closed_without_handler_or_listener(self):
        from config.constants import EVT_CONFIRMATION_REQUIRED
        from core.event_bus import event_bus
        from security.permissions import PermissionManager

        pm = PermissionManager()
        # Ensure no subscriber on this test
        old_subs = list(event_bus._subscribers.get(EVT_CONFIRMATION_REQUIRED, []))
        event_bus.clear(EVT_CONFIRMATION_REQUIRED)
        try:
            assert pm.require_approval("Delete File", "Remove foo.txt", "delete_file") is False
        finally:
            for cb in old_subs:
                event_bus.subscribe(EVT_CONFIRMATION_REQUIRED, cb)

    def test_close_app_denied_when_not_approved(self):
        from ai.agents.automation import AutomationAgent
        from security.permissions import permission_manager

        permission_manager.set_handler(lambda *_args: False)
        try:
            agent = AutomationAgent()
            with patch("subprocess.run") as mock_run:
                resp = agent._close_application("close notepad")
                assert "Cancelled" in resp
                mock_run.assert_not_called()
        finally:
            permission_manager.set_handler(None)

    def test_type_text_denied_when_not_approved(self):
        from ai.agents.automation import AutomationAgent
        from security.permissions import permission_manager

        permission_manager.set_handler(lambda *_args: False)
        try:
            agent = AutomationAgent()
            resp = agent._type_text("type hello world")
            assert "cancelled" in resp.lower()
        finally:
            permission_manager.set_handler(None)

    def test_whatsapp_cancelled_when_not_approved(self):
        from ai.agents.communication import CommunicationAgent
        from security.permissions import permission_manager

        permission_manager.set_handler(lambda *_args: False)
        try:
            agent = CommunicationAgent()
            resp = agent._handle_whatsapp("send message to Mom saying I will be late")
            assert "cancelled" in resp.lower()
        finally:
            permission_manager.set_handler(None)


class TestDocumentRAGHelpers:
    def test_chunk_text_overlap(self):
        from ai.agents.document import chunk_text

        text = " ".join(f"word{i}" for i in range(400))
        chunks = chunk_text(text, chunk_size=200, overlap=40)
        assert len(chunks) > 1
        assert all(len(c) <= 200 for c in chunks)

    def test_extract_plain_text(self, tmp_path: Path):
        from ai.agents.document import DocumentAgent

        f = tmp_path / "notes.txt"
        f.write_text("JARVIS local knowledge base test", encoding="utf-8")
        assert "JARVIS local knowledge base" in DocumentAgent().extract_text(f)


class TestIdentityConstants:
    def test_greeting_is_hey_shanmukha(self):
        from config.constants import GREETING_MESSAGE, USER_DISPLAY_NAME

        assert GREETING_MESSAGE == "Hey Shanmukha."
        assert USER_DISPLAY_NAME == "Shanmukha"

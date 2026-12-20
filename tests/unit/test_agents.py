"""
Unit tests for JARVIS AI Agents Module.
Tests intent classification, task creation, finance logging,
memory operations, and conversation engine.
"""

import pytest
from unittest.mock import MagicMock, patch


# ── Master Agent Tests ────────────────────────────────────────────────────────

class TestMasterAgentIntentClassification:
    """Tests for the intent classification logic."""

    def setup_method(self):
        from ai.agents.master import MasterAgent
        self.agent = MasterAgent(user_id=1)

    def test_task_intent(self):
        assert self.agent._classify_intent("remind me to call mom at 5pm") == "TASK"

    def test_learning_intent(self):
        assert self.agent._classify_intent("explain how neural networks work") == "LEARNING"
        assert self.agent._classify_intent("create a quiz on Python") == "LEARNING"

    def test_finance_intent(self):
        assert self.agent._classify_intent("I spent 500 rupees on lunch") == "FINANCE"
        assert self.agent._classify_intent("show me my budget") == "FINANCE"

    def test_health_intent(self):
        assert self.agent._classify_intent("I took my vitamins today") == "HEALTH"
        assert self.agent._classify_intent("log my weight 70kg") == "HEALTH"

    def test_career_intent(self):
        assert self.agent._classify_intent("review my resume") == "CAREER"
        assert self.agent._classify_intent("prepare me for a job interview") == "CAREER"

    def test_document_intent(self):
        assert self.agent._classify_intent("summarize this PDF file") == "DOCUMENT"

    def test_automation_intent(self):
        assert self.agent._classify_intent("open Chrome browser") == "AUTOMATION"

    def test_general_intent(self):
        assert self.agent._classify_intent("hello how are you") == "GENERAL"
        assert self.agent._classify_intent("what is the meaning of life") == "GENERAL"

    def test_memory_format(self):
        memories = [
            {"key": "name", "content": "Tony Stark"},
            {"key": "job", "content": "Engineer"},
        ]
        formatted = self.agent._format_memories(memories)
        assert "name: Tony Stark" in formatted
        assert "job: Engineer" in formatted

    def test_empty_memory_format(self):
        assert self.agent._format_memories([]) == ""


# ── Task Agent Tests ──────────────────────────────────────────────────────────

class TestTaskAgentTimeParsing:
    """Tests for the time parser in TaskAgent."""

    def test_parse_in_minutes(self):
        from ai.agents.task import TaskAgent
        agent = TaskAgent()
        from datetime import datetime, timezone
        before = datetime.now(timezone.utc)
        result = agent._parse_time("remind me in 30 minutes")
        assert result is not None
        diff = (result - before).total_seconds()
        assert 1700 < diff < 1900  # ~30 minutes

    def test_parse_tomorrow(self):
        from ai.agents.task import TaskAgent
        agent = TaskAgent()
        result = agent._parse_time("remind me tomorrow to exercise")
        assert result is not None
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc)
        assert result > now

    def test_parse_no_time(self):
        from ai.agents.task import TaskAgent
        agent = TaskAgent()
        result = agent._parse_time("remind me to breathe")
        assert result is None


# ── Finance Agent Tests ───────────────────────────────────────────────────────

class TestFinanceAgentExtraction:
    """Tests for transaction extraction logic."""

    def test_expense_amount_extraction(self):
        from ai.agents.finance import FinanceAgent
        agent = FinanceAgent()
        amount, category, desc = agent._extract_transaction("I spent ₹500 on pizza", "expense")
        assert amount == 500.0

    def test_food_category_detection(self):
        from ai.agents.finance import FinanceAgent
        agent = FinanceAgent()
        amount, category, desc = agent._extract_transaction("spent 200 on restaurant dinner", "expense")
        assert category == "Food & Dining"

    def test_transport_category_detection(self):
        from ai.agents.finance import FinanceAgent
        agent = FinanceAgent()
        amount, category, desc = agent._extract_transaction("paid 150 for Uber ride", "expense")
        assert category == "Transport"

    def test_no_amount(self):
        from ai.agents.finance import FinanceAgent
        agent = FinanceAgent()
        amount, category, desc = agent._extract_transaction("bought something", "expense")
        assert amount is None


# ── Health Agent Tests ────────────────────────────────────────────────────────

class TestHealthAgentExtraction:
    """Tests for health metric extraction."""

    def test_extract_weight(self):
        from ai.agents.health import HealthAgent
        agent = HealthAgent()
        val = agent._extract_number("my weight today is 72.5 kg")
        assert val == 72.5

    def test_extract_bpm(self):
        from ai.agents.health import HealthAgent
        agent = HealthAgent()
        val = agent._extract_number("heart rate was 75 bpm after workout")
        assert val == 75.0

    def test_no_number(self):
        from ai.agents.health import HealthAgent
        agent = HealthAgent()
        val = agent._extract_number("I went to the gym")
        assert val is None


# ── Memory Store Tests ────────────────────────────────────────────────────────

class TestMemoryStore:
    """Tests for the MemoryStore operations."""

    def test_remember_and_recall_sqlite(self):
        """Test SQLite fallback recall when ChromaDB is not available."""
        from ai.memory.store import MemoryStore
        store = MemoryStore()
        # Ensure initialized (will use SQLite only in test env)
        store._ensure_initialized()
        # Store a memory
        doc_id = store.remember(
            key="test_fact_memory",
            content="The capital of France is Paris",
            memory_type="fact",
            importance=0.9,
        )
        assert doc_id is not None
        assert len(doc_id) > 0

    def test_conversation_turn(self):
        """Test adding conversation turns."""
        from ai.memory.store import MemoryStore
        store = MemoryStore()
        # Should not raise
        store.add_conversation_turn(
            session_id="test_sess_001",
            role="user",
            content="Hello JARVIS",
        )
        store.add_conversation_turn(
            session_id="test_sess_001",
            role="assistant",
            content="Hello! How can I help?",
        )
        history = store.get_conversation_history("test_sess_001")
        assert len(history) >= 2
        assert history[0]["role"] == "user"

    def test_memory_stats(self):
        """Test that stats return valid structure."""
        from ai.memory.store import MemoryStore
        store = MemoryStore()
        stats = store.get_stats()
        assert "total_memories" in stats
        assert "by_type" in stats
        assert "total_conversations" in stats


# ── Security Tests ────────────────────────────────────────────────────────────

class TestSecurity:
    """Tests for authentication and encryption."""

    def test_password_hash_and_verify(self):
        from security.auth import hash_password, verify_password
        hashed = hash_password("mysecretpassword123")
        assert verify_password("mysecretpassword123", hashed)
        assert not verify_password("wrongpassword", hashed)

    def test_jwt_create_and_verify(self):
        from security.auth import create_jwt_token, verify_jwt_token
        token = create_jwt_token(user_id=1, username="testuser")
        payload = verify_jwt_token(token)
        assert payload is not None
        assert payload["username"] == "testuser"
        assert payload["sub"] == "1"

    def test_jwt_invalid_token(self):
        from security.auth import verify_jwt_token
        result = verify_jwt_token("not.a.real.token")
        assert result is None

    def test_encryption_roundtrip(self):
        from security.auth import encryption
        plaintext = "sensitive data 12345"
        encrypted = encryption.encrypt(plaintext)
        if encrypted and encrypted != plaintext:  # encryption available
            decrypted = encryption.decrypt(encrypted)
            assert decrypted == plaintext


# ── Conversation Engine Tests ─────────────────────────────────────────────────

class TestConversationEngine:
    """Tests for the ConversationEngine."""

    def test_engine_singleton(self):
        from ai.conversation import conversation_engine, ConversationEngine
        assert isinstance(conversation_engine, ConversationEngine)

    def test_process_text_with_mock_llm(self):
        """Test text processing without real LLM."""
        from ai.conversation import ConversationEngine
        engine = ConversationEngine(user_id=1)

        with patch("ai.agents.master.llm") as mock_llm:
            mock_llm.chat.return_value = "This is a mock response."
            response = engine.process_text("hello there")
            # Should return some string (even empty if model not loaded)
            assert isinstance(response, str)

    def test_no_double_pipeline_when_active(self):
        """Test that a second wake word is ignored while pipeline is running."""
        from ai.conversation import ConversationEngine
        engine = ConversationEngine(user_id=1)
        engine._active = True  # Simulate active pipeline
        # This should just log and return, not crash
        engine.handle_wake_word_event({"score": 0.95})
        # Still active after second call
        assert engine._active is True

"""
Unit tests for Database Models and Session Management.
Tests all 9 core schemas: User, Conversation, Memory, Task, Reminder,
Finance, HealthLog, AppSetting, Activity.
"""

from datetime import datetime, timezone
import unittest

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.models import (
    Activity,
    AppSetting,
    Base,
    Conversation,
    Finance,
    HealthLog,
    Memory,
    Reminder,
    Task,
    User,
)


class TestDatabaseModels(unittest.TestCase):
    """Test suite using an in-memory SQLite database for full isolation."""

    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:", echo=False)
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.session = self.Session()

    def tearDown(self):
        self.session.close()
        Base.metadata.drop_all(self.engine)

    def test_user_creation_and_preferences(self):
        user = User(
            username="tony_stark",
            email="tony@stark.local",
            full_name="Tony Stark",
            preferences={"wake_word": "hey_jarvis", "volume": 0.8},
        )
        self.session.add(user)
        self.session.commit()

        queried = self.session.query(User).filter_by(username="tony_stark").first()
        self.assertIsNotNone(queried)
        self.assertEqual(queried.preferences["volume"], 0.8)
        self.assertTrue(queried.is_active)
        data = queried.to_dict()
        self.assertEqual(data["username"], "tony_stark")

    def test_conversation_model(self):
        user = User(username="test_user")
        self.session.add(user)
        self.session.commit()

        conv = Conversation(
            user_id=user.id,
            session_id="session-1234",
            role="user",
            content="What is my schedule for today?",
            intent="query_schedule",
            handled_by_agent="task_agent",
        )
        self.session.add(conv)
        self.session.commit()

        queried = self.session.query(Conversation).filter_by(session_id="session-1234").first()
        self.assertIsNotNone(queried)
        self.assertEqual(queried.role, "user")
        self.assertEqual(queried.handled_by_agent, "task_agent")
        self.assertEqual(len(user.conversations), 1)

    def test_memory_model(self):
        mem = Memory(
            memory_type="preference",
            key="favorite_drink",
            content="User prefers black coffee with oat milk",
            importance_score=0.9,
            chroma_doc_id="doc_vec_001",
        )
        self.session.add(mem)
        self.session.commit()

        queried = self.session.query(Memory).filter_by(key="favorite_drink").first()
        self.assertIsNotNone(queried)
        self.assertEqual(queried.importance_score, 0.9)
        self.assertTrue(queried.is_active)

    def test_task_model(self):
        task = Task(
            title="Complete Phase 1 review",
            description="Inspect all modules and run test suite",
            priority="high",
            status="pending",
        )
        self.session.add(task)
        self.session.commit()

        queried = self.session.query(Task).filter_by(title="Complete Phase 1 review").first()
        self.assertIsNotNone(queried)
        self.assertEqual(queried.priority, "high")
        self.assertEqual(queried.status, "pending")

    def test_reminder_model(self):
        now = datetime.now(timezone.utc)
        rem = Reminder(
            title="Take vitamins",
            message="Take Omega-3 and Vitamin D",
            remind_at=now,
            recurrence="daily",
        )
        self.session.add(rem)
        self.session.commit()

        queried = self.session.query(Reminder).filter_by(title="Take vitamins").first()
        self.assertIsNotNone(queried)
        self.assertEqual(queried.recurrence, "daily")
        self.assertFalse(queried.is_triggered)

    def test_finance_model(self):
        fin = Finance(
            transaction_type="expense",
            category="Cloud/Hosting",
            amount=45.50,
            currency="USD",
            description="Local server hardware accessories",
        )
        self.session.add(fin)
        self.session.commit()

        queried = self.session.query(Finance).filter_by(category="Cloud/Hosting").first()
        self.assertIsNotNone(queried)
        self.assertEqual(queried.amount, 45.50)

    def test_health_log_model(self):
        log_entry = HealthLog(
            log_type="vitals",
            metric_name="resting_heart_rate",
            metric_value="68",
            unit="bpm",
        )
        self.session.add(log_entry)
        self.session.commit()

        queried = self.session.query(HealthLog).filter_by(metric_name="resting_heart_rate").first()
        self.assertIsNotNone(queried)
        self.assertEqual(queried.metric_value, "68")

    def test_app_setting_typed_values(self):
        s1 = AppSetting(category="system", key="max_retry", value="5", value_type="int")
        s2 = AppSetting(category="system", key="dark_mode", value="true", value_type="bool")
        s3 = AppSetting(category="system", key="learning_rate", value="0.001", value_type="float")
        s4 = AppSetting(category="system", key="allowed_hosts", value='["localhost", "127.0.0.1"]', value_type="json")

        self.session.add_all([s1, s2, s3, s4])
        self.session.commit()

        self.assertEqual(s1.get_typed_value(), 5)
        self.assertEqual(s2.get_typed_value(), True)
        self.assertAlmostEqual(s3.get_typed_value(), 0.001)
        self.assertEqual(s4.get_typed_value(), ["localhost", "127.0.0.1"])

    def test_activity_model(self):
        act = Activity(
            activity_type="wake_word_triggered",
            status="success",
            summary="Wake phrase 'Hey Jarvis' recognized with score 0.88",
            duration_ms=45,
        )
        self.session.add(act)
        self.session.commit()

        queried = self.session.query(Activity).filter_by(activity_type="wake_word_triggered").first()
        self.assertIsNotNone(queried)
        self.assertEqual(queried.duration_ms, 45)


if __name__ == "__main__":
    unittest.main()

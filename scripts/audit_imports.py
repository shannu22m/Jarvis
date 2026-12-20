from ai.agents.task import TaskAgent
from ai.agents.finance import FinanceAgent
from ai.agents.health import HealthAgent
from ai.agents.document import DocumentAgent
from ai.agents.automation import AutomationAgent
from ai.agents.learning import LearningAgent
from ai.agents.career import CareerAgent
from ai.agents.master import master_agent
from ai.conversation import conversation_engine
from ai.memory.store import memory_store
from ai.llm.client import llm
from security.auth import hash_password, verify_password, create_jwt_token, verify_jwt_token, encryption
from services.monitor import system_monitor
from backend.main import app
from integrations.weather import weather_client
from integrations.github_client import github_client
from integrations.google_calendar import google_calendar

print("ALL IMPORTS OK")
print("LLM model:", llm.current_model)
stats = memory_store.get_stats()
print("Memory stats:", stats)
snap = system_monitor.get_snapshot()
print("CPU:", snap["cpu"]["percent"], "%, RAM:", snap["memory"]["percent"], "%")
print("JARVIS state:", snap["jarvis_process"])
print("FastAPI routes:", len(app.routes))

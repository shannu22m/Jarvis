"""JARVIS AI Agents Package."""

from ai.agents.automation import AutomationAgent
from ai.agents.career import CareerAgent
from ai.agents.communication import CommunicationAgent
from ai.agents.document import DocumentAgent
from ai.agents.finance import FinanceAgent
from ai.agents.health import HealthAgent
from ai.agents.learning import LearningAgent
from ai.agents.master import MasterAgent, master_agent
from ai.agents.task import TaskAgent

__all__ = [
    "MasterAgent",
    "master_agent",
    "LearningAgent",
    "CareerAgent",
    "TaskAgent",
    "DocumentAgent",
    "AutomationAgent",
    "CommunicationAgent",
    "FinanceAgent",
    "HealthAgent",
]

"""
JARVIS — Master Agent (LangGraph Multi-Agent Orchestrator)
══════════════════════════════════════════════════════════

Central intelligence of JARVIS. Uses LangGraph (StateGraph) to orchestrate:
  1. load_context    → Store user turn + retrieve memories & conversation history
  2. classify_intent → Route accurately across 9 specialized domains
  3. execute_agent   → Invoke the actual specialized agent class
  4. finalize        → Persist assistant turn + emit EVT_CONVERSATION_RESPONSE

Agent Routing Map:
  LEARNING       → LearningAgent
  CAREER         → CareerAgent
  TASK           → TaskAgent
  DOCUMENT       → DocumentAgent
  AUTOMATION     → AutomationAgent
  COMMUNICATION  → CommunicationAgent
  FINANCE        → FinanceAgent
  HEALTH         → HealthAgent
  GENERAL        → Direct local Ollama response

Falls back cleanly to sequential execution if `langgraph` is unavailable.
"""

from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Any, Optional, TypedDict

from ai.llm.client import llm
from ai.memory.store import memory_store
from config.constants import (
    EVT_AGENT_COMPLETED,
    EVT_AGENT_STARTED,
    EVT_CONVERSATION_QUERY,
    EVT_CONVERSATION_RESPONSE,
)
from core.event_bus import event_bus
from core.logger import get_logger
from core.state_manager import JarvisState, state_manager

log = get_logger(__name__)

_PROMPTS_DIR = Path(__file__).resolve().parent.parent.parent / "prompts"


def _load_prompt(name: str) -> str:
    path = _PROMPTS_DIR / f"{name}.txt"
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    return ""


_MASTER_PROMPT = _load_prompt("master")


# ── Intent Classification Patterns (ordered by specificity) ───────────────────
_INTENT_PATTERNS: list[tuple[str, list[str]]] = [
    ("COMMUNICATION", [
        r"\b(gmail|e-?mails?|inbox|whatsapp|send\s+(?:a\s+)?message|draft\s+(?:an?\s+)?e-?mail|reply\s+to|text\s+\w+|google\s+calendar|calendar\s+event)\b",
    ]),
    ("DOCUMENT", [
        r"\b(pdf|docx?|documents?|summarize\s+(?:this|the|my)?\s*file|extract\s+text|ocr|scan\s+(?:this|the)?\s*doc|knowledge\s+base|search\s+(?:my\s+)?docs?)\b",
    ]),
    ("FINANCE", [
        r"\b(money|expenses?|budgets?|spend|spent|spending|income|finance|financial|payments?|paid|bills?|cost|price|salary|invest|rupees?|dollars?|earned|earning|rs\.?|inr|\$)\b",
    ]),
    ("HEALTH", [
        r"\b(medicines?|medications?|pills?|vitamins?|health|symptoms?|workouts?|exercise|sleep|slept|doctor|weight|blood\s+pressure|heart\s+rate|water|diet|fever|pain|headache|sick|nausea|gym|yoga|calories?)\b",
    ]),
    ("CAREER", [
        r"\b(resume|cv|job|interviews?|career|hire|hiring|linkedin|cover\s+letter|ats|promotion|skill\s+gaps?|placement|negotiate)\b",
    ]),
    ("TASK", [
        r"\b(remind|reminders?|to-?dos?|tasks?|schedule|deadlines?|appointments?|due\s+date|agenda|events?)\b",
    ]),
    ("LEARNING", [
        r"\b(study|learn|explain|quiz|flashcards?|notes?|tutor|teach|understand|concepts?|homework|exams?|courses?|lectures?)\b",
    ]),
    ("AUTOMATION", [
        r"\b(open|close|launch|click|type|navigate|automate|browser|desktop|screenshot|volume|mute|unmute|running\s+apps?|search\s+web|google)\b",
    ]),
]


class AgentGraphState(TypedDict, total=False):
    user_input: str
    session_id: str
    user_id: int
    intent: str
    memory_context: str
    history: list[dict]
    extra_context: dict[str, Any]
    response: str


class MasterAgent:
    """Top-level LangGraph multi-agent orchestrator for JARVIS."""

    def __init__(self, user_id: int = 1) -> None:
        self.user_id = user_id
        self._session_id: Optional[str] = None
        self._graph = None
        self._graph_checked = False

    @property
    def session_id(self) -> str:
        if self._session_id is None:
            self._session_id = str(uuid.uuid4())[:8]
        return self._session_id

    def new_session(self) -> str:
        """Start a fresh conversation session."""
        self._session_id = str(uuid.uuid4())[:8]
        return self._session_id

    # ── LangGraph Construction ────────────────────────────────────────────────

    def _get_graph(self):
        if self._graph_checked:
            return self._graph
        self._graph_checked = True

        try:
            from langgraph.graph import END, START, StateGraph  # type: ignore

            workflow = StateGraph(AgentGraphState)
            workflow.add_node("load_context", self._node_load_context)
            workflow.add_node("classify_intent", self._node_classify_intent)
            workflow.add_node("execute_agent", self._node_execute_agent)
            workflow.add_node("finalize", self._node_finalize)

            workflow.add_edge(START, "load_context")
            workflow.add_edge("load_context", "classify_intent")
            workflow.add_edge("classify_intent", "execute_agent")
            workflow.add_edge("execute_agent", "finalize")
            workflow.add_edge("finalize", END)

            self._graph = workflow.compile()
            log.info("MasterAgent: LangGraph StateGraph compiled")
        except ImportError:
            log.debug("MasterAgent: langgraph not installed — using sequential runner")
            self._graph = None
        except Exception as exc:
            log.warning(f"MasterAgent: LangGraph init failed ({exc}) — using sequential runner")
            self._graph = None

        return self._graph

    # ── Public Entry Point ────────────────────────────────────────────────────

    def process(
        self,
        user_input: str,
        context: Optional[dict] = None,
    ) -> str:
        """Process a user request through the orchestrated multi-agent graph."""
        state_manager.set_state(JarvisState.THINKING)
        event_bus.emit(EVT_CONVERSATION_QUERY, {"text": user_input, "session": self.session_id})

        initial: AgentGraphState = {
            "user_input": user_input,
            "session_id": self.session_id,
            "user_id": self.user_id,
            "extra_context": context or {},
        }

        graph = self._get_graph()
        if graph is not None:
            result = graph.invoke(initial)
        else:
            result = dict(initial)
            result.update(self._node_load_context(result))
            result.update(self._node_classify_intent(result))
            result.update(self._node_execute_agent(result))
            result.update(self._node_finalize(result))

        return result.get("response", "")

    # ── Graph Nodes ───────────────────────────────────────────────────────────

    def _node_load_context(self, state: AgentGraphState) -> dict[str, Any]:
        user_input = state["user_input"]
        session_id = state["session_id"]
        user_id = state["user_id"]

        memory_store.add_conversation_turn(
            session_id=session_id,
            role="user",
            content=user_input,
            user_id=user_id,
        )
        relevant = memory_store.recall(user_input, top_k=5, user_id=user_id)
        history = memory_store.get_conversation_history(session_id, limit=10)
        return {
            "memory_context": self._format_memories(relevant),
            "history": history,
        }

    def _node_classify_intent(self, state: AgentGraphState) -> dict[str, Any]:
        intent = self._classify_intent(state["user_input"])
        log.info(f"MasterAgent: intent={intent}, input='{state['user_input'][:60]}'")
        return {"intent": intent}

    def _node_execute_agent(self, state: AgentGraphState) -> dict[str, Any]:
        intent = state.get("intent", "GENERAL")
        event_bus.emit(EVT_AGENT_STARTED, {"agent": intent, "input": state["user_input"]})
        try:
            response = self._route(
                intent=intent,
                user_input=state["user_input"],
                memory_context=state.get("memory_context", ""),
                history=state.get("history", []),
                extra_context=state.get("extra_context", {}),
            )
        except Exception as exc:
            log.error(f"Agent routing failed ({intent}): {exc}")
            response = "I encountered an error processing your request. Please try again."
        finally:
            event_bus.emit(EVT_AGENT_COMPLETED, {"agent": intent})
        return {"response": response}

    def _node_finalize(self, state: AgentGraphState) -> dict[str, Any]:
        response = state.get("response", "")
        intent = state.get("intent", "GENERAL")
        memory_store.add_conversation_turn(
            session_id=state["session_id"],
            role="assistant",
            content=response,
            user_id=state["user_id"],
            intent=intent,
            agent=intent,
        )
        event_bus.emit(EVT_CONVERSATION_RESPONSE, {"text": response, "intent": intent})
        return {"response": response}

    # ── Intent Classification & Routing ───────────────────────────────────────

    def _classify_intent(self, text: str) -> str:
        """Classify user text into a specialized agent domain."""
        text_lower = (text or "").lower()
        for intent, patterns in _INTENT_PATTERNS:
            for pattern in patterns:
                if re.search(pattern, text_lower):
                    return intent
        return "GENERAL"

    def _route(
        self,
        intent: str,
        user_input: str,
        memory_context: str,
        history: list[dict],
        extra_context: Optional[dict],
    ) -> str:
        """Dispatch to the corresponding specialized agent instance."""
        if intent == "LEARNING":
            from ai.agents.learning import LearningAgent
            return LearningAgent().process(
                user_input,
                history=history[-6:],
                memory_context=memory_context,
                user_id=self.user_id,
            )
        if intent == "CAREER":
            from ai.agents.career import CareerAgent
            resume_text = (extra_context or {}).get("resume_text")
            return CareerAgent().process(
                user_input,
                history=history[-6:],
                memory_context=memory_context,
                resume_text=resume_text,
            )
        if intent == "FINANCE":
            from ai.agents.finance import FinanceAgent
            return FinanceAgent(user_id=self.user_id).process(
                user_input, history=history[-6:], memory_context=memory_context
            )
        if intent == "HEALTH":
            from ai.agents.health import HealthAgent
            return HealthAgent(user_id=self.user_id).process(
                user_input, history=history[-6:], memory_context=memory_context
            )
        if intent == "TASK":
            from ai.agents.task import TaskAgent
            return TaskAgent(user_id=self.user_id).process(
                user_input, history=history[-6:], memory_context=memory_context
            )
        if intent == "DOCUMENT":
            from ai.agents.document import DocumentAgent
            file_path = (extra_context or {}).get("file_path")
            return DocumentAgent().process(
                user_input, file_path=file_path, memory_context=memory_context
            )
        if intent == "AUTOMATION":
            from ai.agents.automation import AutomationAgent
            return AutomationAgent().process(
                user_input, memory_context=memory_context
            )
        if intent == "COMMUNICATION":
            from ai.agents.communication import CommunicationAgent
            return CommunicationAgent().process(
                user_input, memory_context=memory_context
            )
        return self._general_response(user_input, memory_context, history)

    def _general_response(
        self,
        user_input: str,
        memory_context: str,
        history: list[dict],
    ) -> str:
        system = _MASTER_PROMPT
        if memory_context:
            system += f"\n\nWHAT YOU KNOW ABOUT THE USER:\n{memory_context}"
        return llm.chat(
            prompt=user_input,
            system=system,
            history=history[-8:],
        )

    @staticmethod
    def _format_memories(memories: list[dict]) -> str:
        if not memories:
            return ""
        lines = []
        for m in memories:
            key = m.get("key", "")
            content = m.get("content", "")
            if key and content:
                lines.append(f"- {key}: {content}")
            elif content:
                lines.append(f"- {content}")
        return "\n".join(lines)


# ── Global Singleton ──────────────────────────────────────────────────────────
master_agent = MasterAgent(user_id=1)

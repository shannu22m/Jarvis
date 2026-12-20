"""
JARVIS — Learning Agent
══════════════════════

Specialized AI tutor for study assistance, notes generation, quizzes,
concept explanation, and study planning.

Capabilities:
  - Explain any concept clearly with examples
  - Generate structured study notes
  - Create quiz questions and flashcards
  - Build personalized study plans
  - Recommend learning resources
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from ai.llm.client import llm
from core.logger import get_logger

log = get_logger(__name__)


def _load_learning_prompt() -> str:
    try:
        p = Path(__file__).resolve().parent.parent.parent / "prompts" / "learning.txt"
        return p.read_text(encoding="utf-8").strip()
    except Exception:
        return "You are an expert tutor. Explain concepts clearly with examples."


_LEARNING_SYSTEM = _load_learning_prompt()


class LearningAgent:
    """AI tutor with note generation, quiz creation, and study planning."""

    def process(
        self,
        user_input: str,
        history: Optional[list[dict]] = None,
        memory_context: str = "",
        user_id: int = 1,
    ) -> str:
        """Route learning requests to specialized handlers."""
        text_lower = user_input.lower()

        if any(w in text_lower for w in ["quiz", "test me", "question", "flashcard"]):
            return self._generate_quiz(user_input)
        elif any(w in text_lower for w in ["notes", "note", "summarize topic", "study notes"]):
            return self._generate_notes(user_input)
        elif any(w in text_lower for w in ["plan", "schedule", "roadmap", "how to learn", "how do i learn"]):
            return self._create_study_plan(user_input)
        elif any(w in text_lower for w in ["explain", "what is", "how does", "what are", "define", "meaning of"]):
            return self._explain_concept(user_input)
        else:
            system = _LEARNING_SYSTEM
            if memory_context:
                system += f"\n\nUSER CONTEXT:\n{memory_context}"
            return llm.chat(prompt=user_input, system=system, history=history)

    def _explain_concept(self, user_input: str) -> str:
        """Explain a concept with examples and analogies."""
        prompt = f"""The student is asking: {user_input}

Please provide:
1. A clear, simple explanation
2. A real-world analogy or example
3. Key points to remember
4. A follow-up question to check understanding"""

        return llm.chat(prompt=prompt, system=_LEARNING_SYSTEM)

    def _generate_notes(self, user_input: str) -> str:
        """Generate structured study notes on a topic."""
        prompt = f"""Create comprehensive study notes for: {user_input}

Format the notes with:
## Overview
[Brief overview]

## Key Concepts
[Bullet points of main ideas]

## Important Details
[Deeper explanation]

## Examples
[Concrete examples]

## Summary
[3-5 point summary]

## Review Questions
[3 self-test questions]"""

        return llm.chat(prompt=prompt, system=_LEARNING_SYSTEM)

    def _generate_quiz(self, user_input: str) -> str:
        """Generate quiz questions on a topic."""
        prompt = f"""Create a 5-question quiz for: {user_input}

For each question:
Q[N]: [Question]
A) [Option A]
B) [Option B]
C) [Option C]
D) [Option D]
✅ Answer: [Correct letter and explanation]

Make questions progressively harder. Include a mix of recall, understanding, and application questions."""

        return llm.chat(prompt=prompt, system=_LEARNING_SYSTEM)

    def _create_study_plan(self, user_input: str) -> str:
        """Create a personalized study plan / learning roadmap."""
        prompt = f"""Create a structured study plan for: {user_input}

Include:
## Goal
[Clear learning objective]

## Weekly Plan (4 weeks)
### Week 1: Foundations
- Topics to cover
- Resources recommended
- Daily time commitment

### Week 2-4: [Continue...]

## Resources
- Free online courses
- YouTube channels
- Books/Documentation
- Practice platforms

## Milestones
[How to know you're progressing]

## Tips for Success
[Study strategies specific to this topic]"""

        return llm.chat(prompt=prompt, system=_LEARNING_SYSTEM)

"""
JARVIS — Career Agent
═════════════════════

Professional career advisor for resume analysis, interview prep,
job search strategy, and career planning.

Capabilities:
  - Resume analysis and improvement suggestions
  - ATS compatibility checking
  - Interview question generation and feedback
  - Career path planning
  - Skill gap analysis
  - LinkedIn profile optimization
  - Cover letter assistance
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from ai.llm.client import llm
from core.logger import get_logger

log = get_logger(__name__)


def _load_career_prompt() -> str:
    try:
        p = Path(__file__).resolve().parent.parent.parent / "prompts" / "career.txt"
        return p.read_text(encoding="utf-8").strip()
    except Exception:
        return "You are an expert career advisor. Provide professional, actionable career guidance."


_CAREER_SYSTEM = _load_career_prompt()


class CareerAgent:
    """Career advisor with resume analysis and interview prep."""

    def process(
        self,
        user_input: str,
        history: Optional[list[dict]] = None,
        memory_context: str = "",
        resume_text: Optional[str] = None,
    ) -> str:
        """Route career requests to specialized handlers."""
        text_lower = user_input.lower()

        if any(w in text_lower for w in ["resume", "cv", "ats check", "improve my resume"]):
            if resume_text:
                return self._analyze_resume(resume_text, user_input)
            return self._resume_advice(user_input)
        elif any(w in text_lower for w in ["interview", "interview question", "practice interview", "mock interview"]):
            return self._interview_prep(user_input)
        elif any(w in text_lower for w in ["career path", "career plan", "what career", "skill gap", "transition"]):
            return self._career_planning(user_input)
        elif any(w in text_lower for w in ["cover letter"]):
            return self._cover_letter(user_input)
        elif any(w in text_lower for w in ["linkedin", "profile", "networking"]):
            return self._linkedin_advice(user_input)
        elif any(w in text_lower for w in ["salary", "negotiate", "offer"]):
            return self._salary_advice(user_input)
        else:
            system = _CAREER_SYSTEM
            if memory_context:
                system += f"\n\nUSER CONTEXT:\n{memory_context}"
            return llm.chat(prompt=user_input, system=system, history=history)

    def _analyze_resume(self, resume_text: str, user_input: str) -> str:
        """Analyze a resume and provide structured feedback."""
        truncated = resume_text[:5000]
        prompt = f"""Analyze this resume and provide detailed feedback:

RESUME:
{truncated}

USER REQUEST: {user_input}

Please evaluate:
1. **Overall Score** (1-10) with reasoning
2. **Strengths** (what's working well)
3. **Critical Improvements** (must fix)
4. **ATS Optimization** (keyword suggestions)
5. **Format & Structure** (layout feedback)
6. **Specific Rewrites** (example improved bullet points)
7. **Next Steps** (prioritized action list)"""

        return llm.chat(prompt=prompt, system=_CAREER_SYSTEM)

    def _resume_advice(self, user_input: str) -> str:
        """General resume advice without a specific resume."""
        return llm.chat(
            prompt=f"{user_input}\n\nPlease provide specific, actionable resume advice.",
            system=_CAREER_SYSTEM,
        )

    def _interview_prep(self, user_input: str) -> str:
        """Generate interview questions and coaching."""
        prompt = f"""Help with interview preparation for: {user_input}

Please provide:
1. **Top 10 Common Questions** for this role/industry
2. **Behavioral Questions** (STAR method format)
3. **Technical Questions** (if applicable)
4. **Questions to Ask the Interviewer**
5. **Interview Tips** specific to this role
6. **Common Mistakes to Avoid**

For each behavioral question, provide a sample strong answer framework."""

        return llm.chat(prompt=prompt, system=_CAREER_SYSTEM)

    def _career_planning(self, user_input: str) -> str:
        """Career path planning and skill gap analysis."""
        prompt = f"""Help with career planning for: {user_input}

Please provide:
1. **Career Pathway Options** (3 potential paths)
2. **Required Skills** for each path
3. **Skill Gap Analysis** (common gaps and how to fill them)
4. **Timeline** (realistic 1-year and 3-year milestones)
5. **Learning Resources** (free courses, certifications)
6. **Job Market Insights** for these paths
7. **First 3 Action Steps** to take immediately"""

        return llm.chat(prompt=prompt, system=_CAREER_SYSTEM)

    def _cover_letter(self, user_input: str) -> str:
        """Assist with cover letter writing."""
        prompt = f"""Help write a cover letter for: {user_input}

Create a professional cover letter template with:
- Strong opening paragraph that grabs attention
- 2 body paragraphs highlighting relevant experience
- Specific examples of achievements
- Closing paragraph with clear call to action

Make it ATS-friendly and customize it based on the role/company mentioned."""

        return llm.chat(prompt=prompt, system=_CAREER_SYSTEM)

    def _linkedin_advice(self, user_input: str) -> str:
        """LinkedIn profile optimization advice."""
        prompt = f"""Provide LinkedIn profile optimization advice for: {user_input}

Include:
1. **Headline** optimization (formula for maximum impact)
2. **About Section** structure and keywords
3. **Experience** descriptions (how to rewrite)
4. **Skills** section strategy
5. **Networking** tips and connection strategies
6. **Content Strategy** for building thought leadership
7. **Keywords** to include for recruiters"""

        return llm.chat(prompt=prompt, system=_CAREER_SYSTEM)

    def _salary_advice(self, user_input: str) -> str:
        """Salary negotiation and compensation advice."""
        prompt = f"""Provide salary negotiation advice for: {user_input}

Include:
1. **Research Strategy** (how to find market rates)
2. **Negotiation Script** (exact words to use)
3. **Anchoring Strategy** (when to name a number first)
4. **Benefits Negotiation** (beyond base salary)
5. **Common Mistakes** to avoid
6. **Counter-offer Script** (how to respond)"""

        return llm.chat(prompt=prompt, system=_CAREER_SYSTEM)

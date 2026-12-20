"""
JARVIS — Finance Agent
═════════════════════

Manages personal finances: income/expense tracking, budgets, summaries.

Capabilities:
  - Log expenses and income via natural language
  - Show spending summaries by category
  - Budget monitoring
  - Financial advice and trends
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Optional

from ai.llm.client import llm
from core.logger import get_logger
from database.models import Finance
from database.session import get_db_session

log = get_logger(__name__)

_FINANCE_SYSTEM = """You are the JARVIS Finance Agent. Help the user track income, expenses, and budgets.
When logging transactions, extract: amount, category, description, and type (income/expense).
Always confirm transactions clearly and provide useful financial insights."""


def _load_finance_prompt() -> str:
    try:
        from pathlib import Path
        p = Path(__file__).resolve().parent.parent.parent / "prompts" / "finance.txt"
        return p.read_text(encoding="utf-8").strip()
    except Exception:
        return _FINANCE_SYSTEM


_SYSTEM = _load_finance_prompt()


class FinanceAgent:
    """Personal finance manager with NLP transaction parsing."""

    def __init__(self, user_id: int = 1) -> None:
        self.user_id = user_id

    def process(
        self,
        user_input: str,
        history: Optional[list[dict]] = None,
        memory_context: str = "",
    ) -> str:
        """Route finance requests."""
        text_lower = user_input.lower()

        if any(w in text_lower for w in ["spent", "paid", "bought", "expense", "cost me", "log expense", "add expense"]):
            return self._log_expense(user_input)
        elif any(w in text_lower for w in ["earned", "income", "received", "salary", "payment received"]):
            return self._log_income(user_input)
        elif any(w in text_lower for w in ["summary", "spending", "how much", "total", "breakdown", "report"]):
            return self._spending_summary()
        else:
            system = _SYSTEM
            if memory_context:
                system += f"\n\nUSER CONTEXT:\n{memory_context}"
            return llm.chat(prompt=user_input, system=system, history=history)

    def _log_expense(self, text: str) -> str:
        """Parse and log an expense transaction."""
        amount, category, description = self._extract_transaction(text, "expense")
        if amount is None:
            return "How much did you spend? Please tell me the amount and what it was for."

        try:
            with get_db_session() as session:
                fin = Finance(
                    user_id=self.user_id,
                    transaction_type="expense",
                    category=category,
                    amount=amount,
                    currency="INR",
                    description=description,
                    transaction_date=datetime.now(timezone.utc),
                )
                session.add(fin)
            log.info(f"Expense logged: ₹{amount:.2f} [{category}]")
            return f"Expense logged: ₹{amount:.2f} for {category} — {description}"
        except Exception as exc:
            log.error(f"Finance log failed: {exc}")
            return "I couldn't log that expense. Please try again."

    def _log_income(self, text: str) -> str:
        """Parse and log an income transaction."""
        amount, category, description = self._extract_transaction(text, "income")
        if amount is None:
            return "How much did you receive? Please include the amount."

        try:
            with get_db_session() as session:
                fin = Finance(
                    user_id=self.user_id,
                    transaction_type="income",
                    category=category,
                    amount=amount,
                    currency="INR",
                    description=description,
                    transaction_date=datetime.now(timezone.utc),
                )
                session.add(fin)
            log.info(f"Income logged: ₹{amount:.2f} [{category}]")
            return f"Income recorded: ₹{amount:.2f} from {category}"
        except Exception as exc:
            log.error(f"Income log failed: {exc}")
            return "I couldn't record that income. Please try again."

    def _spending_summary(self) -> str:
        """Generate a spending summary by category."""
        try:
            with get_db_session() as session:
                records = (
                    session.query(Finance)
                    .filter_by(user_id=self.user_id, transaction_type="expense")
                    .all()
                )
                if not records:
                    return "No expenses recorded yet. Start tracking by telling me what you spent!"

                # Aggregate by category
                totals: dict[str, float] = {}
                for r in records:
                    totals[r.category] = totals.get(r.category, 0) + r.amount

                total = sum(totals.values())
                lines = [f"💰 Total spending: ₹{total:.2f}", ""]
                lines.append("By category:")
                for cat, amt in sorted(totals.items(), key=lambda x: -x[1]):
                    pct = (amt / total * 100) if total > 0 else 0
                    lines.append(f"  • {cat}: ₹{amt:.2f} ({pct:.0f}%)")

                return "\n".join(lines)
        except Exception as exc:
            log.error(f"Summary failed: {exc}")
            return "I couldn't generate a summary right now."

    @staticmethod
    def _extract_transaction(text: str, tx_type: str) -> tuple[Optional[float], str, str]:
        """Extract amount, category, description from text."""
        # Amount extraction (handles ₹, Rs., $, plain number)
        amount_match = re.search(r"[₹$]?\s*(\d+(?:\.\d{1,2})?)\s*(?:rupees?|rs\.?|dollars?)?", text, re.IGNORECASE)
        amount = float(amount_match.group(1)) if amount_match else None

        # Category heuristic
        text_lower = text.lower()
        category = "General"
        cat_map = {
            "food|restaurant|lunch|dinner|breakfast|meal|eat|pizza|coffee|chai|snack": "Food & Dining",
            "transport|uber|ola|cab|bus|metro|petrol|fuel|auto": "Transport",
            "shopping|amazon|flipkart|clothes|shoes|buy": "Shopping",
            "bill|electricity|water|internet|mobile|recharge|subscription": "Bills & Utilities",
            "entertainment|movie|netflix|spotify|game|fun": "Entertainment",
            "health|medicine|doctor|pharmacy|gym|hospital": "Health",
            "education|course|book|tuition|college": "Education",
            "grocery|vegetables|fruits|supermarket|kirana": "Groceries",
        }
        for pattern, cat in cat_map.items():
            if re.search(pattern, text_lower):
                category = cat
                break

        description = text[:100].strip()
        return amount, category, description

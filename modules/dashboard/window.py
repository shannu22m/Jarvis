"""
JARVIS — Futuristic Iron Man-Inspired Dashboard (PySide6)
═════════════════════════════════════════════════════════

Dark sci-fi command center with blue & cyan accents, an animated
Arc-Reactor assistant core visualization, and all 13 sections:
  1. Home (metrics, Arc Reactor status, recent conversations)
  2. Voice Assistant (push-to-talk, interrupt, text chat)
  3. AI Agents (status & quick invocation for all 8 specialized agents)
  4. Memory Center (browse, semantic search, add, delete)
  5. Task Manager (list, add, complete)
  6. Document Manager (upload PDF/DOCX/TXT, index to local RAG, search)
  7. Learning Center (concept explain, notes, quiz, study plan)
  8. Career Center (resume advice, ATS, interview prep)
  9. Finance Manager (summary, add expense/income)
 10. Health Manager (recent logs, quick log, medical disclaimer)
 11. Communication Center (Gmail / Calendar / WhatsApp drafts)
 12. System Monitor (live CPU, RAM, disk, network, JARVIS process)
 13. Settings (runtime Ollama model, voice, confirmation toggle)
"""

from __future__ import annotations

import math
from typing import Optional

from PySide6.QtCore import QObject, QPointF, Qt, QThread, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QStatusBar,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from config.constants import APP_NAME, APP_VERSION
from config.settings import settings
from core.logger import get_logger
from core.state_manager import JarvisState, state_manager

log = get_logger(__name__)

# ── Iron Man Cyan/Blue Dark Palette ───────────────────────────────────────────
_BG = "#050b16"
_SIDEBAR = "#071022"
_CARD = "#0b1830"
_BORDER = "#163057"
_CYAN = "#00e5ff"
_BLUE = "#0088ff"
_TEXT = "#e6f4ff"
_MUTED = "#7898b8"
_SUCCESS = "#00e5a0"
_WARN = "#ffb74d"
_DANGER = "#ff5370"

_STYLESHEET = f"""
QMainWindow {{
    background-color: {_BG};
}}
QWidget {{
    background-color: transparent;
    color: {_TEXT};
    font-family: 'Segoe UI', 'Inter', sans-serif;
    font-size: 13px;
}}
QFrame#card {{
    background-color: {_CARD};
    border: 1px solid {_BORDER};
    border-radius: 10px;
}}
QPushButton {{
    background-color: {_CARD};
    color: {_TEXT};
    border: 1px solid {_BORDER};
    border-radius: 8px;
    padding: 8px 14px;
    font-weight: 500;
}}
QPushButton:hover {{
    background-color: #10264a;
    border-color: {_CYAN};
    color: {_CYAN};
}}
QPushButton#accent_btn {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {_CYAN}, stop:1 {_BLUE});
    color: #02101d;
    border: none;
    font-weight: 700;
}}
QPushButton#danger_btn {{
    background-color: rgba(255, 83, 112, 0.14);
    border: 1px solid {_DANGER};
    color: {_DANGER};
}}
QLineEdit, QTextEdit, QComboBox {{
    background-color: {_CARD};
    color: {_TEXT};
    border: 1px solid {_BORDER};
    border-radius: 8px;
    padding: 8px 12px;
}}
QLineEdit:focus, QTextEdit:focus, QComboBox:focus {{
    border-color: {_CYAN};
}}
QListWidget {{
    background-color: {_CARD};
    border: 1px solid {_BORDER};
    border-radius: 8px;
    outline: none;
}}
QListWidget::item {{
    padding: 9px 12px;
    border-bottom: 1px solid {_BORDER};
}}
QListWidget::item:selected {{
    background-color: #122c52;
    color: {_CYAN};
}}
QScrollArea {{
    border: none;
}}
QStatusBar {{
    background-color: {_SIDEBAR};
    color: {_MUTED};
    border-top: 1px solid {_BORDER};
    font-size: 11px;
}}
"""


# ── Animated Arc Reactor Assistant Widget ─────────────────────────────────────
class ArcReactorWidget(QWidget):
    """Rotating glowing cyan ring visualizer reflecting JARVIS state."""

    def __init__(self, size: int = 128, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._angle = 0.0
        self._pulse = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(40)

    def _tick(self) -> None:
        speed = 3.2 if state_manager.state in (JarvisState.THINKING, JarvisState.LISTENING, JarvisState.SPEAKING) else 0.9
        self._angle = (self._angle + speed) % 360.0
        self._pulse = (self._pulse + 4.0) % 360.0
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx, cy = self.width() / 2, self.height() / 2
        r = min(cx, cy) - 8

        st = state_manager.state
        if st == JarvisState.ERROR:
            primary = QColor(_DANGER)
        elif st == JarvisState.SPEAKING:
            primary = QColor(_SUCCESS)
        elif st == JarvisState.SLEEPING:
            primary = QColor(_MUTED)
        else:
            primary = QColor(_CYAN)

        glow_alpha = int(50 + 45 * ((math.sin(math.radians(self._pulse)) + 1) / 2))
        glow = QColor(primary.red(), primary.green(), primary.blue(), glow_alpha)

        # Outer halo
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(QPointF(cx, cy), r, r)

        # Rotating arc segments
        pen = QPen(primary, 3)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for offset in (0, 120, 240):
            p.drawArc(
                int(cx - r + 6),
                int(cy - r + 6),
                int((r - 6) * 2),
                int((r - 6) * 2),
                int((self._angle + offset) * 16),
                int(75 * 16),
            )

        # Inner counter-rotating ring
        inner_r = r * 0.62
        p.setPen(QPen(QColor(_BLUE), 2))
        for offset in (0, 90, 180, 270):
            p.drawArc(
                int(cx - inner_r),
                int(cy - inner_r),
                int(inner_r * 2),
                int(inner_r * 2),
                int((-self._angle * 1.4 + offset) * 16),
                int(50 * 16),
            )

        # Core
        core_r = r * (0.28 + 0.04 * math.sin(math.radians(self._pulse)))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(primary)
        p.drawEllipse(QPointF(cx, cy), core_r, core_r)
        p.end()


# ── Background Worker ─────────────────────────────────────────────────────────
class _AgentTaskWorker(QObject):
    finished = Signal(str)

    def __init__(self, fn) -> None:
        super().__init__()
        self._fn = fn

    @Slot()
    def run(self) -> None:
        try:
            self.finished.emit(str(self._fn()))
        except Exception as exc:
            self.finished.emit(f"Error: {exc}")


# ── Stat Card ─────────────────────────────────────────────────────────────────
class StatCard(QFrame):
    def __init__(self, title: str, value: str = "—", unit: str = "", accent: str = _CYAN) -> None:
        super().__init__()
        self.setFixedHeight(86)
        self.setStyleSheet(f"""
            QFrame {{
                background-color: {_CARD};
                border: 1px solid {_BORDER};
                border-left: 3px solid {accent};
                border-radius: 10px;
            }}
        """)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        t = QLabel(title)
        t.setStyleSheet(f"color: {_MUTED}; font-size: 11px; border: none;")
        row = QHBoxLayout()
        self._val = QLabel(value)
        self._val.setStyleSheet(f"color: {_TEXT}; font-size: 21px; font-weight: 700; border: none;")
        self._unit = QLabel(unit)
        self._unit.setStyleSheet(f"color: {_CYAN}; font-size: 11px; border: none;")
        row.addWidget(self._val)
        row.addWidget(self._unit)
        row.addStretch()
        lay.addWidget(t)
        lay.addLayout(row)

    def update_value(self, value: str, unit: str = "") -> None:
        self._val.setText(value)
        self._unit.setText(unit)


class NavButton(QPushButton):
    def __init__(self, icon_text: str, label: str, key: str) -> None:
        super().__init__(f"{icon_text}  {label}")
        self.key = key
        self.setCheckable(True)
        self.setFixedHeight(36)
        self.setStyleSheet(f"""
            QPushButton {{
                background: transparent;
                border: none;
                border-radius: 7px;
                text-align: left;
                padding-left: 12px;
                color: {_MUTED};
                font-size: 12.5px;
            }}
            QPushButton:hover {{
                background-color: {_CARD};
                color: {_TEXT};
            }}
            QPushButton:checked {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 rgba(0,229,255,0.18), stop:1 transparent);
                color: {_CYAN};
                border-left: 3px solid {_CYAN};
                font-weight: 600;
            }}
        """)


# ── Main Dashboard Window ─────────────────────────────────────────────────────
class DashboardWindow(QMainWindow):
    """JARVIS Futuristic Command Center (13 sections)."""

    _NAV_ITEMS = [
        ("home", "⌂", "Home"),
        ("voice", "◉", "Voice Assistant"),
        ("agents", "◈", "AI Agents"),
        ("memory", "◎", "Memory Center"),
        ("tasks", "☑", "Task Manager"),
        ("documents", "▤", "Document Manager"),
        ("learning", "◆", "Learning Center"),
        ("career", "▲", "Career Center"),
        ("finance", "◇", "Finance Manager"),
        ("health", "♥", "Health Manager"),
        ("communication", "✉", "Communication Center"),
        ("monitor", "▣", "System Monitor"),
        ("settings", "⚙", "Settings"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} — Personal AI Operating System")
        self.resize(1320, 820)
        self.setMinimumSize(1024, 680)
        self.setStyleSheet(_STYLESHEET)
        self.setWindowIcon(self._build_icon())

        self._workers: list[tuple[QThread, _AgentTaskWorker]] = []
        self._nav_buttons: dict[str, NavButton] = {}
        self._section_indices: dict[str, int] = {}

        central = QWidget()
        central.setStyleSheet(f"background-color: {_BG};")
        self.setCentralWidget(central)

        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_sidebar())

        self._pages = QStackedWidget()
        builders = {
            "home": self._build_home_page,
            "voice": self._build_voice_page,
            "agents": self._build_agents_page,
            "memory": self._build_memory_page,
            "tasks": self._build_tasks_page,
            "documents": self._build_documents_page,
            "learning": self._build_learning_page,
            "career": self._build_career_page,
            "finance": self._build_finance_page,
            "health": self._build_health_page,
            "communication": self._build_communication_page,
            "monitor": self._build_monitor_page,
            "settings": self._build_settings_page,
        }
        for idx, (key, _ico, _lbl) in enumerate(self._NAV_ITEMS):
            self._section_indices[key] = idx
            self._pages.addWidget(builders[key]())
        root.addWidget(self._pages)

        self._status_bar = QStatusBar()
        self.setStatusBar(self._status_bar)
        self._update_statusbar()

        self._stats_timer = QTimer(self)
        self._stats_timer.timeout.connect(self._refresh_stats)
        self._stats_timer.start(3000)

        self.navigate_to("home")
        self._refresh_stats()
        log.debug("DashboardWindow initialized with 13 sections")

    # ── Navigation ────────────────────────────────────────────────────────────
    def navigate_to(self, section: str) -> None:
        idx = self._section_indices.get(section, 0)
        self._pages.setCurrentIndex(idx)
        for key, btn in self._nav_buttons.items():
            btn.setChecked(key == section)
        if section == "memory":
            self._load_memories()
        elif section == "tasks":
            self._load_tasks()
        elif section == "finance":
            self._load_finance()
        elif section == "health":
            self._load_health()
        elif section == "monitor":
            self._load_monitor_details()

    def _run_async(self, fn, callback) -> None:
        thread = QThread(self)
        worker = _AgentTaskWorker(fn)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(callback)
        worker.finished.connect(thread.quit)
        thread.finished.connect(lambda: self._cleanup_worker(thread, worker))
        self._workers.append((thread, worker))
        thread.start()

    def _cleanup_worker(self, thread: QThread, worker: _AgentTaskWorker) -> None:
        try:
            self._workers.remove((thread, worker))
        except ValueError:
            pass
        worker.deleteLater()
        thread.deleteLater()

    # ── Sidebar & Icon ────────────────────────────────────────────────────────
    def _build_icon(self) -> QIcon:
        px = QPixmap(32, 32)
        px.fill(Qt.GlobalColor.transparent)
        p = QPainter(px)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(QColor(5, 11, 22))
        p.setPen(QPen(QColor(_CYAN), 2))
        p.drawEllipse(2, 2, 28, 28)
        p.setFont(QFont("Consolas", 14, QFont.Weight.Bold))
        p.drawText(px.rect(), Qt.AlignmentFlag.AlignCenter, "J")
        p.end()
        return QIcon(px)

    def _build_sidebar(self) -> QFrame:
        sb = QFrame()
        sb.setFixedWidth(225)
        sb.setStyleSheet(f"background-color: {_SIDEBAR}; border-right: 1px solid {_BORDER};")
        lay = QVBoxLayout(sb)
        lay.setContentsMargins(10, 14, 10, 12)
        lay.setSpacing(3)

        title = QLabel("J.A.R.V.I.S")
        title.setStyleSheet(f"color: {_CYAN}; font-family: Consolas; font-size: 18px; font-weight: 800; letter-spacing: 3px; border: none;")
        sub = QLabel(f"Personal OS • {settings.user_name}")
        sub.setStyleSheet(f"color: {_MUTED}; font-size: 10px; border: none; margin-bottom: 8px;")
        lay.addWidget(title)
        lay.addWidget(sub)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        nav_container = QWidget()
        nav_lay = QVBoxLayout(nav_container)
        nav_lay.setContentsMargins(0, 0, 0, 0)
        nav_lay.setSpacing(2)
        for key, ico, lbl in self._NAV_ITEMS:
            btn = NavButton(ico, lbl, key)
            btn.clicked.connect(lambda _checked=False, k=key: self.navigate_to(k))
            self._nav_buttons[key] = btn
            nav_lay.addWidget(btn)
        nav_lay.addStretch()
        scroll.setWidget(nav_container)
        lay.addWidget(scroll)

        self._state_badge = QLabel("● Idle")
        self._state_badge.setStyleSheet(f"color: {_CYAN}; font-size: 11px; padding: 6px; border: none;")
        lay.addWidget(self._state_badge)
        return sb

    # ── Helpers ───────────────────────────────────────────────────────────────
    def _page_header(self, title: str, subtitle: str = "") -> QVBoxLayout:
        box = QVBoxLayout()
        lbl = QLabel(title)
        lbl.setStyleSheet(f"color: {_TEXT}; font-size: 22px; font-weight: 700;")
        box.addWidget(lbl)
        if subtitle:
            sub = QLabel(subtitle)
            sub.setStyleSheet(f"color: {_MUTED}; font-size: 12px;")
            box.addWidget(sub)
        return box

    def _build_quick_agent_page(self, title: str, subtitle: str, placeholder: str, domain_hint: str) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)
        lay.addLayout(self._page_header(title, subtitle))

        out = QTextEdit()
        out.setReadOnly(True)
        out.setPlaceholderText("JARVIS response will appear here…")

        row = QHBoxLayout()
        inp = QLineEdit()
        inp.setPlaceholderText(placeholder)
        inp.setFixedHeight(40)
        btn = QPushButton("Send")
        btn.setObjectName("accent_btn")
        btn.setFixedSize(90, 40)

        def _submit():
            text = inp.text().strip()
            if not text:
                return
            inp.clear()
            out.append(f"\nYou: {text}\nJARVIS: Thinking…")
            self._run_async(
                lambda: self._call_chat(f"{domain_hint}{text}".strip()),
                lambda resp: out.append(f"JARVIS: {resp}\n"),
            )

        btn.clicked.connect(_submit)
        inp.returnPressed.connect(_submit)
        row.addWidget(inp)
        row.addWidget(btn)
        lay.addWidget(out)
        lay.addLayout(row)
        return page

    @staticmethod
    def _call_chat(text: str) -> str:
        from ai.conversation import conversation_engine
        return conversation_engine.process_text(text)

    # ── 1. Home ───────────────────────────────────────────────────────────────
    def _build_home_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(16)

        hero = QHBoxLayout()
        self._reactor = ArcReactorWidget(124)
        hero.addWidget(self._reactor)
        info = QVBoxLayout()
        hi = QLabel(f"Welcome back, {settings.user_name}")
        hi.setStyleSheet(f"color: {_TEXT}; font-size: 26px; font-weight: 700;")
        tag = QLabel("Voice-first local Personal Operating System — say 'Hey Jarvis'")
        tag.setStyleSheet(f"color: {_CYAN}; font-size: 13px;")
        info.addStretch()
        info.addWidget(hi)
        info.addWidget(tag)
        info.addStretch()
        hero.addLayout(info)
        hero.addStretch()
        lay.addLayout(hero)

        cards = QHBoxLayout()
        self._cpu_card = StatCard("CPU USAGE", "0", "%", _CYAN)
        self._ram_card = StatCard("MEMORY", "0", "%", _BLUE)
        self._battery_card = StatCard("BATTERY", "—", "", _SUCCESS)
        self._state_card = StatCard("ASSISTANT STATE", "Idle", "", _CYAN)
        for c in (self._cpu_card, self._ram_card, self._battery_card, self._state_card):
            cards.addWidget(c)
        lay.addLayout(cards)

        # Live service readiness strip (real status, no fake values)
        status_row = QHBoxLayout()
        self._ollama_badge = QLabel("Ollama: checking…")
        self._mic_badge = QLabel("Mic: checking…")
        self._backend_badge = QLabel("API: localhost")
        self._oauth_badge = QLabel("Google OAuth: disconnected")
        for b in (self._ollama_badge, self._mic_badge, self._backend_badge, self._oauth_badge):
            b.setStyleSheet(
                f"background-color: {_CARD}; border: 1px solid {_BORDER}; "
                f"border-radius: 6px; padding: 6px 10px; color: {_MUTED}; font-size: 11px;"
            )
            status_row.addWidget(b)
        lay.addLayout(status_row)

        recent_lbl = QLabel("Recent Conversations")
        recent_lbl.setStyleSheet(f"color: {_MUTED}; font-size: 12px; font-weight: 600;")
        lay.addWidget(recent_lbl)
        self._recent_list = QListWidget()
        lay.addWidget(self._recent_list)
        return page

    # ── 2. Voice Assistant ────────────────────────────────────────────────────
    def _build_voice_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)
        lay.addLayout(self._page_header("Voice Assistant", "Talk by voice or type directly to JARVIS"))

        ctrl = QHBoxLayout()
        listen_btn = QPushButton("🎤  Listen Once")
        listen_btn.setObjectName("accent_btn")
        stop_btn = QPushButton("⏹  Stop Speaking")
        stop_btn.setObjectName("danger_btn")
        self._voice_log = QTextEdit()
        self._voice_log.setReadOnly(True)

        def _listen():
            from ai.conversation import conversation_engine
            self._voice_log.append("JARVIS: Listening…")
            self._run_async(
                lambda: (conversation_engine.run_conversation_turn(allow_followup=False) or "Turn finished."),
                lambda msg: self._voice_log.append(f"System: {msg}"),
            )

        def _stop():
            from ai.conversation import conversation_engine
            conversation_engine.interrupt()
            self._voice_log.append("System: Interrupted.")

        listen_btn.clicked.connect(_listen)
        stop_btn.clicked.connect(_stop)
        ctrl.addWidget(listen_btn)
        ctrl.addWidget(stop_btn)
        ctrl.addStretch()
        lay.addLayout(ctrl)
        lay.addWidget(self._voice_log)

        row = QHBoxLayout()
        self._chat_input = QLineEdit()
        self._chat_input.setPlaceholderText("Type a command for JARVIS…")
        self._chat_input.setFixedHeight(40)
        send_btn = QPushButton("Send")
        send_btn.setObjectName("accent_btn")
        send_btn.setFixedSize(90, 40)
        send_btn.clicked.connect(self._send_chat)
        self._chat_input.returnPressed.connect(self._send_chat)
        row.addWidget(self._chat_input)
        row.addWidget(send_btn)
        lay.addLayout(row)
        return page

    def _send_chat(self) -> None:
        text = self._chat_input.text().strip()
        if not text:
            return
        self._chat_input.clear()
        self._voice_log.append(f"\nYou: {text}")
        self._run_async(
            lambda: self._call_chat(text),
            lambda resp: self._voice_log.append(f"JARVIS: {resp}\n"),
        )

    # ── 3. AI Agents ──────────────────────────────────────────────────────────
    def _build_agents_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(14)
        lay.addLayout(self._page_header("AI Agents", "LangGraph Master Agent + 8 specialized domain agents"))

        grid = QGridLayout()
        agents = [
            ("Master Agent", "LangGraph orchestration & intent routing", "home"),
            ("Learning Agent", "Explanations, notes, quizzes, study plans", "learning"),
            ("Career Agent", "Resume analysis, ATS, interview prep", "career"),
            ("Task Agent", "Tasks, deadlines, reminders, APScheduler", "tasks"),
            ("Document Agent", "PDF/DOCX/OCR & local ChromaDB RAG", "documents"),
            ("Automation Agent", "Safety-gated desktop & browser control", "voice"),
            ("Finance Agent", "Income, expenses, budgets, categories", "finance"),
            ("Health Agent", "Vitals, medicine reminders (local only)", "health"),
            ("Communication Agent", "Gmail, Calendar & WhatsApp drafts", "communication"),
        ]
        for idx, (name, desc, target) in enumerate(agents):
            card = QFrame()
            card.setObjectName("card")
            cl = QVBoxLayout(card)
            lbl = QLabel(f"● {name}")
            lbl.setStyleSheet(f"color: {_CYAN}; font-weight: 700; border: none;")
            dl = QLabel(desc)
            dl.setWordWrap(True)
            dl.setStyleSheet(f"color: {_MUTED}; font-size: 11.5px; border: none;")
            open_btn = QPushButton("Open")
            open_btn.clicked.connect(lambda _c=False, t=target: self.navigate_to(t))
            cl.addWidget(lbl)
            cl.addWidget(dl)
            cl.addWidget(open_btn)
            grid.addWidget(card, idx // 3, idx % 3)
        lay.addLayout(grid)
        lay.addStretch()
        return page

    # ── 4. Memory Center ──────────────────────────────────────────────────────
    def _build_memory_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)
        lay.addLayout(self._page_header("Memory Center", "Short-term, long-term & semantic ChromaDB memory"))

        srow = QHBoxLayout()
        self._mem_search = QLineEdit()
        self._mem_search.setPlaceholderText("Semantic search stored memories…")
        sbtn = QPushButton("Search")
        sbtn.clicked.connect(self._search_memories)
        rbtn = QPushButton("↻ Reload")
        rbtn.clicked.connect(self._load_memories)
        ebtn = QPushButton("Edit")
        ebtn.clicked.connect(self._edit_selected_memory)
        xbtn = QPushButton("Export JSON")
        xbtn.clicked.connect(self._export_memories)
        dbtn = QPushButton("Delete Selected")
        dbtn.setObjectName("danger_btn")
        dbtn.clicked.connect(self._delete_selected_memory)
        srow.addWidget(self._mem_search)
        srow.addWidget(sbtn)
        srow.addWidget(rbtn)
        srow.addWidget(ebtn)
        srow.addWidget(xbtn)
        srow.addWidget(dbtn)
        lay.addLayout(srow)

        self._mem_stats = QLabel("Total memories: 0")
        self._mem_stats.setStyleSheet(f"color: {_MUTED}; font-size: 12px;")
        lay.addWidget(self._mem_stats)
        self._mem_list = QListWidget()
        lay.addWidget(self._mem_list)
        return page

    def _load_memories(self) -> None:
        try:
            from database.models import Memory
            from database.session import get_db_session
            with get_db_session() as session:
                rows = (
                    session.query(Memory)
                    .filter_by(is_active=True)
                    .order_by(Memory.importance_score.desc())
                    .limit(100)
                    .all()
                )
                self._mem_list.clear()
                for r in rows:
                    item = QListWidgetItem(f"[{r.memory_type}] {r.key}: {r.content[:120]}")
                    item.setData(Qt.ItemDataRole.UserRole, r.id)
                    self._mem_list.addItem(item)
                self._mem_stats.setText(f"Total active memories: {len(rows)}")
        except Exception as exc:
            log.debug(f"Memory load failed: {exc}")

    def _search_memories(self) -> None:
        q = self._mem_search.text().strip()
        if not q:
            return
        try:
            from ai.memory.store import memory_store
            hits = memory_store.recall(q, top_k=10)
            self._mem_list.clear()
            for r in hits:
                item = QListWidgetItem(f"[{r.get('memory_type', '?')}] {r.get('key', '?')}: {r.get('content', '')[:120]}")
                self._mem_list.addItem(item)
            self._mem_stats.setText(f"Found {len(hits)} semantic matches for '{q}'")
        except Exception as exc:
            log.debug(f"Memory search failed: {exc}")

    def _edit_selected_memory(self) -> None:
        from PySide6.QtWidgets import QInputDialog

        item = self._mem_list.currentItem()
        if not item:
            return
        mem_id = item.data(Qt.ItemDataRole.UserRole)
        if mem_id is None:
            return
        new_text, ok = QInputDialog.getText(self, "Edit Memory", "Updated content:", text=item.text())
        if ok and new_text.strip():
            from ai.memory.store import memory_store
            memory_store.update_memory(int(mem_id), new_text.strip())
            self._load_memories()

    def _export_memories(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export Memories", "jarvis_memories.json", "JSON (*.json)")
        if not path:
            return
        from pathlib import Path
        from ai.memory.store import memory_store
        data = memory_store.export_memories(Path(path))
        self._status_bar.showMessage(f"Exported {len(data)} memories to {path}", 4000)

    def _delete_selected_memory(self) -> None:
        from PySide6.QtWidgets import QMessageBox

        item = self._mem_list.currentItem()
        if not item:
            return
        mem_id = item.data(Qt.ItemDataRole.UserRole)
        if mem_id is None:
            return
        reply = QMessageBox.question(
            self,
            "Delete Memory",
            f"Delete this memory?\n\n{item.text()}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            from ai.memory.store import memory_store
            memory_store.delete_memory(int(mem_id))
            self._load_memories()
        except Exception as exc:
            log.error(f"Delete memory failed: {exc}")

    # ── 5. Task Manager ───────────────────────────────────────────────────────
    def _build_tasks_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)
        lay.addLayout(self._page_header("Task Manager", "Manage tasks, deadlines & reminders"))

        row = QHBoxLayout()
        self._task_input = QLineEdit()
        self._task_input.setPlaceholderText("Add a new task…")
        self._task_input.returnPressed.connect(self._quick_add_task)
        add_btn = QPushButton("+ Add")
        add_btn.setObjectName("accent_btn")
        add_btn.clicked.connect(self._quick_add_task)
        done_btn = QPushButton("✓ Mark Done")
        done_btn.clicked.connect(self._complete_selected_task)
        row.addWidget(self._task_input)
        row.addWidget(add_btn)
        row.addWidget(done_btn)
        lay.addLayout(row)

        self._task_list = QListWidget()
        lay.addWidget(self._task_list)
        return page

    def _load_tasks(self) -> None:
        try:
            from database.models import Task
            from database.session import get_db_session
            with get_db_session() as session:
                rows = session.query(Task).filter_by(status="pending").order_by(Task.created_at.desc()).limit(50).all()
                self._task_list.clear()
                for r in rows:
                    due = f" — due {r.due_date.strftime('%b %d')}" if r.due_date else ""
                    item = QListWidgetItem(f"[{r.priority.upper()}] {r.title}{due}")
                    item.setData(Qt.ItemDataRole.UserRole, r.id)
                    self._task_list.addItem(item)
        except Exception as exc:
            log.debug(f"Task load failed: {exc}")

    def _quick_add_task(self) -> None:
        title = self._task_input.text().strip()
        if not title:
            return
        try:
            from database.models import Task
            from database.session import get_db_session
            with get_db_session() as session:
                session.add(Task(title=title, status="pending", priority="medium"))
            self._task_input.clear()
            self._load_tasks()
        except Exception as exc:
            log.error(f"Add task failed: {exc}")

    def _complete_selected_task(self) -> None:
        item = self._task_list.currentItem()
        if not item:
            return
        tid = item.data(Qt.ItemDataRole.UserRole)
        if tid is None:
            return
        try:
            from database.models import Task
            from database.session import get_db_session
            with get_db_session() as session:
                row = session.query(Task).filter_by(id=tid).first()
                if row:
                    row.status = "completed"
            self._load_tasks()
        except Exception as exc:
            log.error(f"Complete task failed: {exc}")

    # ── 6. Document Manager (RAG) ─────────────────────────────────────────────
    def _build_documents_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)
        lay.addLayout(self._page_header("Document Manager", "Local PDF/DOCX/TXT/Image RAG indexed in ChromaDB"))

        ctrl = QHBoxLayout()
        upload_btn = QPushButton("📄  Upload & Index Document")
        upload_btn.setObjectName("accent_btn")
        list_btn = QPushButton("List Indexed")
        rm_btn = QPushButton("Remove Selected")
        rm_btn.setObjectName("danger_btn")
        self._doc_query = QLineEdit()
        self._doc_query.setPlaceholderText("Ask a question across your indexed documents…")
        ask_btn = QPushButton("Ask")
        ctrl.addWidget(upload_btn)
        ctrl.addWidget(list_btn)
        ctrl.addWidget(rm_btn)
        ctrl.addWidget(self._doc_query)
        ctrl.addWidget(ask_btn)
        lay.addLayout(ctrl)

        self._doc_list = QListWidget()
        self._doc_list.setMaximumHeight(120)
        lay.addWidget(self._doc_list)

        self._doc_output = QTextEdit()
        self._doc_output.setReadOnly(True)
        lay.addWidget(self._doc_output)

        def _refresh_docs():
            from ai.agents.document import DocumentAgent
            self._doc_list.clear()
            for entry in DocumentAgent().list_indexed_documents():
                item = QListWidgetItem(f"{entry['source']} ({entry['chunks']} chunks)")
                item.setData(Qt.ItemDataRole.UserRole, entry["source"])
                self._doc_list.addItem(item)

        def _remove_doc():
            item = self._doc_list.currentItem()
            if not item:
                return
            src = item.data(Qt.ItemDataRole.UserRole)
            from ai.agents.document import DocumentAgent
            removed = DocumentAgent().remove_document(src)
            self._doc_output.append(f"Removed '{src}' ({removed} chunks).")
            _refresh_docs()

        def _upload():
            path, _ = QFileDialog.getOpenFileName(
                self, "Select Document", "", "Documents (*.pdf *.docx *.txt *.md *.csv *.png *.jpg)"
            )
            if not path:
                return
            self._doc_output.append(f"Indexing: {path} …")
            from ai.agents.document import DocumentAgent
            self._run_async(
                lambda: DocumentAgent().ingest_and_handle(path, "summarize"),
                lambda res: (self._doc_output.append(f"{res}\n"), _refresh_docs()),
            )

        def _ask():
            q = self._doc_query.text().strip()
            if not q:
                return
            self._doc_query.clear()
            from ai.agents.document import DocumentAgent
            self._run_async(
                lambda: DocumentAgent().process(f"search my docs: {q}"),
                lambda res: self._doc_output.append(f"\nQ: {q}\nA: {res}\n"),
            )

        upload_btn.clicked.connect(_upload)
        list_btn.clicked.connect(_refresh_docs)
        rm_btn.clicked.connect(_remove_doc)
        ask_btn.clicked.connect(_ask)
        return page

    # ── 7–8. Learning & Career Centers ────────────────────────────────────────
    def _build_learning_page(self) -> QWidget:
        return self._build_quick_agent_page(
            "Learning Center",
            "Concept explanations, structured notes, quizzes & study plans",
            "Ask e.g. 'Explain transformers with an example' or 'Create a Python quiz'",
            "",
        )

    def _build_career_page(self) -> QWidget:
        return self._build_quick_agent_page(
            "Career Center",
            "Resume analysis, ATS scoring, skill gaps & interview prep",
            "Ask e.g. 'Give me technical interview questions for Python backend'",
            "",
        )

    # ── 9. Finance Manager ────────────────────────────────────────────────────
    def _build_finance_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)
        lay.addLayout(self._page_header("Finance Manager", "Local income/expense tracking (no banking auto-transactions)"))

        row = QHBoxLayout()
        self._fin_input = QLineEdit()
        self._fin_input.setPlaceholderText("e.g. 'I spent 350 rupees on lunch' or 'show budget'")
        btn = QPushButton("Log / Ask")
        btn.setObjectName("accent_btn")
        btn.clicked.connect(self._submit_finance)
        row.addWidget(self._fin_input)
        row.addWidget(btn)
        lay.addLayout(row)

        self._fin_list = QListWidget()
        lay.addWidget(self._fin_list)
        return page

    def _submit_finance(self) -> None:
        text = self._fin_input.text().strip()
        if not text:
            return
        self._fin_input.clear()
        self._run_async(lambda: self._call_chat(text), lambda _r: self._load_finance())

    def _load_finance(self) -> None:
        try:
            from database.models import Finance
            from database.session import get_db_session
            with get_db_session() as session:
                rows = session.query(Finance).order_by(Finance.created_at.desc()).limit(50).all()
                self._fin_list.clear()
                for r in rows:
                    sign = "+" if r.transaction_type == "income" else "-"
                    self._fin_list.addItem(f"[{r.category}] {sign}{r.currency} {r.amount:.2f} — {r.description or ''}")
        except Exception as exc:
            log.debug(f"Finance load failed: {exc}")

    # ── 10. Health Manager ────────────────────────────────────────────────────
    def _build_health_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)
        lay.addLayout(self._page_header(
            "Health Manager",
            "Stored locally only. Not a substitute for professional medical advice.",
        ))

        row = QHBoxLayout()
        self._health_input = QLineEdit()
        self._health_input.setPlaceholderText("e.g. 'Log my weight 70 kg' or 'I took my vitamins'")
        btn = QPushButton("Log")
        btn.setObjectName("accent_btn")
        btn.clicked.connect(self._submit_health)
        row.addWidget(self._health_input)
        row.addWidget(btn)
        lay.addLayout(row)

        self._health_list = QListWidget()
        lay.addWidget(self._health_list)
        return page

    def _submit_health(self) -> None:
        text = self._health_input.text().strip()
        if not text:
            return
        self._health_input.clear()
        self._run_async(lambda: self._call_chat(text), lambda _r: self._load_health())

    def _load_health(self) -> None:
        try:
            from database.models import HealthLog
            from database.session import get_db_session
            with get_db_session() as session:
                rows = session.query(HealthLog).order_by(HealthLog.created_at.desc()).limit(50).all()
                self._health_list.clear()
                for r in rows:
                    self._health_list.addItem(f"[{r.log_type}] {r.metric_name}: {r.metric_value} {r.unit or ''}")
        except Exception as exc:
            log.debug(f"Health load failed: {exc}")

    # ── 11. Communication Center ──────────────────────────────────────────────
    def _build_communication_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)
        lay.addLayout(self._page_header(
            "Communication Center",
            "Dedicated Gmail & Calendar OAuth (personal Gmail stays disconnected) + WhatsApp drafts",
        ))

        status_row = QHBoxLayout()
        self._comm_status_lbl = QLabel("Checking OAuth status…")
        self._comm_status_lbl.setStyleSheet(f"color: {_CYAN}; font-size: 12px;")
        disc_gmail = QPushButton("Disconnect Gmail")
        disc_cal = QPushButton("Disconnect Calendar")
        ref_btn = QPushButton("Refresh Status")

        def _update_comm_status():
            from integrations.gmail_client import gmail_client
            from integrations.google_calendar import google_calendar
            gs = gmail_client.get_status()
            cs = google_calendar.get_status()
            self._comm_status_lbl.setText(
                f"Gmail: {gs['account']} (readonly={gs['readonly_only']})  |  "
                f"Calendar: {cs['account']} (readonly={cs['readonly_only']})"
            )

        def _disc_gmail():
            from integrations.gmail_client import gmail_client
            gmail_client.disconnect()
            _update_comm_status()

        def _disc_cal():
            from integrations.google_calendar import google_calendar
            google_calendar.disconnect()
            _update_comm_status()

        ref_btn.clicked.connect(_update_comm_status)
        disc_gmail.clicked.connect(_disc_gmail)
        disc_cal.clicked.connect(_disc_cal)
        status_row.addWidget(self._comm_status_lbl)
        status_row.addStretch()
        status_row.addWidget(ref_btn)
        status_row.addWidget(disc_gmail)
        status_row.addWidget(disc_cal)
        lay.addLayout(status_row)
        _update_comm_status()

        out = QTextEdit()
        out.setReadOnly(True)
        out.setPlaceholderText("Drafts and inbox summaries appear here (sending always requires confirmation)…")
        row = QHBoxLayout()
        inp = QLineEdit()
        inp.setPlaceholderText("e.g. 'Draft an email to my professor' or 'Check my inbox'")
        inp.setFixedHeight(40)
        btn = QPushButton("Send")
        btn.setObjectName("accent_btn")
        btn.setFixedSize(90, 40)

        def _submit():
            text = inp.text().strip()
            if not text:
                return
            inp.clear()
            out.append(f"\nYou: {text}\nJARVIS: Working…")
            self._run_async(lambda: self._call_chat(text), lambda resp: out.append(f"JARVIS: {resp}\n"))

        btn.clicked.connect(_submit)
        inp.returnPressed.connect(_submit)
        row.addWidget(inp)
        row.addWidget(btn)
        lay.addWidget(out)
        lay.addLayout(row)
        return page

    # ── 12. System Monitor ────────────────────────────────────────────────────
    def _build_monitor_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)
        lay.addLayout(self._page_header("System Monitor", "Real-time CPU, RAM, disk, network & JARVIS process"))

        refresh = QPushButton("↻ Refresh Metrics")
        refresh.setFixedWidth(160)
        refresh.clicked.connect(self._load_monitor_details)
        lay.addWidget(refresh)

        self._monitor_text = QTextEdit()
        self._monitor_text.setReadOnly(True)
        self._monitor_text.setFont(QFont("Consolas", 11))
        lay.addWidget(self._monitor_text)
        return page

    def _load_monitor_details(self) -> None:
        try:
            import json
            from services.monitor import SystemMonitor
            snap = SystemMonitor().get_snapshot()
            self._monitor_text.setPlainText(json.dumps(snap, indent=2))
        except Exception as exc:
            self._monitor_text.setPlainText(f"Could not read system metrics: {exc}")

    # ── 13. Settings ──────────────────────────────────────────────────────────
    def _build_settings_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(14)
        lay.addLayout(self._page_header("Settings", "Runtime configuration (local-only, free open-source stack)"))

        model_lbl = QLabel("Local Ollama Model:")
        self._model_combo = QComboBox()
        for m in ("llama3.2:3b", "qwen3:4b", "qwen2.5:7b", "deepseek-r1:7b"):
            self._model_combo.addItem(m)
        self._model_combo.setCurrentText(settings.ollama_model)

        self._confirm_cb = QCheckBox("Mandatory confirmation for sensitive actions (always enforced)")
        self._confirm_cb.setChecked(True)
        self._confirm_cb.setEnabled(False)

        self._conv_cb = QCheckBox("Enable multi-turn Conversation Mode after wake word")
        self._conv_cb.setChecked(settings.conversation_mode)

        tz_lbl = QLabel(f"Local Timezone: {settings.user_timezone}")
        tz_lbl.setStyleSheet(f"color: {_MUTED}; font-size: 12px;")

        save_btn = QPushButton("Save & Apply Settings")
        save_btn.setObjectName("accent_btn")
        save_btn.setFixedWidth(210)
        save_btn.clicked.connect(self._apply_settings)

        lay.addWidget(model_lbl)
        lay.addWidget(self._model_combo)
        lay.addWidget(self._confirm_cb)
        lay.addWidget(self._conv_cb)
        lay.addWidget(tz_lbl)
        lay.addWidget(save_btn)
        lay.addStretch()
        return page

    def _apply_settings(self) -> None:
        from ai.llm.client import llm
        from database.models import AppSetting
        from database.session import get_db_session

        model = self._model_combo.currentText()
        settings.ollama_model = model
        settings.conversation_mode = self._conv_cb.isChecked()
        llm.switch_model(model)

        # Persist across restarts in SQLite
        try:
            with get_db_session() as session:
                for key, val, vtype in (
                    ("ollama_model", model, "string"),
                    ("conversation_mode", str(settings.conversation_mode).lower(), "bool"),
                ):
                    row = session.query(AppSetting).filter_by(key=key).first()
                    if row:
                        row.value = val
                    else:
                        session.add(AppSetting(category="ai", key=key, value=val, value_type=vtype))
        except Exception as exc:
            log.warning(f"Could not persist settings: {exc}")

        self._update_statusbar()
        self._status_bar.showMessage(f"Saved settings — Ollama model: {model}", 4000)

    # ── Periodic Updates ──────────────────────────────────────────────────────
    def _refresh_stats(self) -> None:
        try:
            import psutil
            cpu = psutil.cpu_percent(interval=None)
            mem = psutil.virtual_memory()
            battery = psutil.sensors_battery()
            self._cpu_card.update_value(f"{cpu:.0f}", "%")
            self._ram_card.update_value(f"{mem.percent:.0f}", "%")
            if battery:
                self._battery_card.update_value(f"{battery.percent:.0f}", "%")
            self._state_card.update_value(state_manager.label)
            self._state_badge.setText(f"● {state_manager.label}")
        except Exception:
            pass
        self._refresh_service_badges()
        self._load_recent_conversations()

    def _refresh_service_badges(self) -> None:
        try:
            from integrations.gmail_client import gmail_client
            from integrations.google_calendar import google_calendar
            g_ok = gmail_client.has_token
            c_ok = google_calendar.has_token
            self._oauth_badge.setText(
                f"Gmail: {'connected' if g_ok else 'off'} | Calendar: {'connected' if c_ok else 'off'}"
            )
            self._backend_badge.setText(f"API: {settings.backend_host}:{settings.backend_port} (auth)")
        except Exception:
            pass
        try:
            import sounddevice as sd
            inputs = sum(1 for d in sd.query_devices() if d["max_input_channels"] > 0)
            self._mic_badge.setText(f"Mic: {inputs} input(s)")
        except Exception:
            self._mic_badge.setText("Mic: unavailable")
        try:
            from ai.llm.client import llm
            self._ollama_badge.setText(f"Ollama: {settings.ollama_model}")
        except Exception:
            self._ollama_badge.setText("Ollama: unavailable")

    def _load_recent_conversations(self) -> None:
        try:
            from database.models import Conversation
            from database.session import get_db_session
            with get_db_session() as session:
                rows = session.query(Conversation).order_by(Conversation.created_at.desc()).limit(15).all()
                self._recent_list.clear()
                for r in rows:
                    who = settings.user_name if r.role == "user" else APP_NAME
                    self._recent_list.addItem(f"{who}: {r.content[:110]}")
        except Exception:
            pass

    def _update_statusbar(self) -> None:
        self._status_bar.showMessage(
            f"{APP_NAME} v{APP_VERSION}  |  LLM: Ollama/{settings.ollama_model}  |  "
            f"TTS: {settings.tts_engine}  |  DB: SQLite + ChromaDB"
        )

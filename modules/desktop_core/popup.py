"""
JARVIS — Floating Popup Notification

A premium dark-glass popup that slides up from the bottom-right corner
whenever the wake word is detected.

Features
────────
- Frameless, translucent, always-on-top window
- Dark glassmorphism background with rounded corners
- Animated pulsing green orb (voice activity indicator)
- Smooth slide-up + fade-in entrance animation
- Smooth fade-out exit (auto after 4 s or on close button)
- Cyan/green gradient left accent bar
- Subtle gradient border
- "JARVIS" monospace title + greeting message

Usage::

    popup = JarvisPopup()
    popup.show_greeting("Hello! How can I assist you?")
"""

import math

from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QPropertyAnimation,
    Qt,
    QTimer,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


# ─────────────────────────────────────────────────────────────────────────────
#  Pulsing Orb Widget
# ─────────────────────────────────────────────────────────────────────────────

class _PulseOrb(QWidget):
    """Animated green pulsing orb — indicates JARVIS is awake."""

    ORB_COLOR = QColor(0, 255, 140)
    GLOW_COLOR = QColor(0, 255, 140)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(22, 22)
        self._phase = 0

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    def start(self) -> None:
        self._phase = 0
        self._timer.start(40)   # ~25 fps

    def stop(self) -> None:
        self._timer.stop()
        self.update()

    def _tick(self) -> None:
        self._phase = (self._phase + 3) % 360
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        cx = self.width() / 2
        cy = self.height() / 2
        pulse = (math.sin(math.radians(self._phase)) + 1) / 2   # 0.0 → 1.0

        # Outer glow rings
        for radius, base_alpha in ((10, 25), (8, 50), (6, 90)):
            alpha = int(base_alpha * pulse)
            p.setBrush(QColor(0, 255, 140, alpha))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPoint(int(cx), int(cy)), radius, radius)

        # Core dot
        p.setBrush(self.ORB_COLOR)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPoint(int(cx), int(cy)), 5, 5)
        p.end()


# ─────────────────────────────────────────────────────────────────────────────
#  Popup Window
# ─────────────────────────────────────────────────────────────────────────────

class JarvisPopup(QWidget):
    """
    Premium floating notification popup for JARVIS wake-word events.

    Call show_greeting(message) from the Qt main thread only.
    """

    _WIDTH = 360
    _HEIGHT = 115
    _MARGIN_RIGHT = 20
    _MARGIN_BOTTOM = 52      # above Windows taskbar
    _AUTO_HIDE_MS = 4500     # auto-dismiss delay

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._setup_window()
        self._build_ui()
        self._setup_timers()
        # Animation handles (kept as instance attrs to survive GC)
        self._fade_anim: QPropertyAnimation | None = None
        self._pos_anim: QPropertyAnimation | None = None

    # ─── Window Setup ─────────────────────────────────────────────────────────

    def _setup_window(self) -> None:
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.BypassWindowManagerHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedSize(self._WIDTH, self._HEIGHT)

    # ─── UI Layout ────────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 14, 16, 12)
        root.setSpacing(5)

        # ── Header row ────────────────────────────────────────────────────────
        hdr = QHBoxLayout()
        hdr.setSpacing(8)

        self._orb = _PulseOrb(self)

        title = QLabel("J.A.R.V.I.S")
        title.setFont(QFont("Consolas", 10, QFont.Weight.Bold))
        title.setStyleSheet("color: #00ff8c; letter-spacing: 3px; background: transparent;")

        close_btn = QPushButton("✕")
        close_btn.setFixedSize(22, 22)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setStyleSheet(
            """
            QPushButton {
                background: transparent;
                color: rgba(180, 190, 220, 140);
                border: none;
                font-size: 12px;
                border-radius: 11px;
            }
            QPushButton:hover {
                color: #ffffff;
                background: rgba(255, 255, 255, 28);
            }
            """
        )
        close_btn.clicked.connect(self.hide_popup)

        hdr.addWidget(self._orb)
        hdr.addWidget(title)
        hdr.addStretch()
        hdr.addWidget(close_btn)

        # ── Divider ───────────────────────────────────────────────────────────
        divider = QWidget()
        divider.setFixedHeight(1)
        divider.setStyleSheet("background: rgba(0, 255, 140, 25);")

        # ── Message ───────────────────────────────────────────────────────────
        self._msg = QLabel("Hey Shanmukha.")
        self._msg.setFont(QFont("Segoe UI", 10))
        self._msg.setStyleSheet("color: rgba(210, 225, 255, 0.92); background: transparent;")
        self._msg.setWordWrap(True)

        # ── Bottom hint ───────────────────────────────────────────────────────
        hint = QLabel("Standing by…")
        hint.setFont(QFont("Segoe UI", 8))
        hint.setStyleSheet("color: rgba(130, 145, 185, 0.65); background: transparent;")

        root.addLayout(hdr)
        root.addWidget(divider)
        root.addWidget(self._msg)
        root.addWidget(hint)

    # ─── Custom Paint — Glass Background ──────────────────────────────────────

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = self.rect().adjusted(1, 1, -1, -1)

        # Rounded rect clip path
        path = QPainterPath()
        path.addRoundedRect(rect, 14, 14)

        # ── Dark glass background ─────────────────────────────────────────────
        p.fillPath(path, QColor(7, 7, 20, 238))

        # ── Left accent gradient bar ──────────────────────────────────────────
        bar = QPainterPath()
        bar.addRoundedRect(1, 22, 4, self._HEIGHT - 44, 2, 2)
        bar_grad = QLinearGradient(0, 20, 0, self._HEIGHT - 24)
        bar_grad.setColorAt(0.0, QColor(0, 200, 120, 0))
        bar_grad.setColorAt(0.25, QColor(0, 255, 140, 255))
        bar_grad.setColorAt(0.75, QColor(0, 190, 255, 200))
        bar_grad.setColorAt(1.0, QColor(80, 60, 255, 0))
        p.fillPath(bar, QBrush(bar_grad))

        # ── Subtle gradient border ────────────────────────────────────────────
        border_grad = QLinearGradient(0, 0, rect.width(), rect.height())
        border_grad.setColorAt(0.0, QColor(0, 255, 140, 90))
        border_grad.setColorAt(0.45, QColor(0, 160, 255, 45))
        border_grad.setColorAt(1.0, QColor(110, 60, 255, 25))
        p.strokePath(path, QPen(QBrush(border_grad), 1.2))

        p.end()

    # ─── Position ─────────────────────────────────────────────────────────────

    def _target_pos(self) -> QPoint:
        screen = QApplication.primaryScreen().availableGeometry()
        return QPoint(
            screen.right() - self._WIDTH - self._MARGIN_RIGHT,
            screen.bottom() - self._HEIGHT - self._MARGIN_BOTTOM,
        )

    # ─── Timers ───────────────────────────────────────────────────────────────

    def _setup_timers(self) -> None:
        self._dismiss_timer = QTimer(self)
        self._dismiss_timer.setSingleShot(True)
        self._dismiss_timer.timeout.connect(self.hide_popup)

    # ─── Public API ───────────────────────────────────────────────────────────

    def show_greeting(self, message: str = "Hello! How can I assist you?") -> None:
        """
        Display the popup with a slide-up + fade-in animation.
        Safe to call only from the Qt main thread.
        """
        self._msg.setText(message)

        target = self._target_pos()
        start = QPoint(target.x(), target.y() + 24)

        self.move(start)
        self.setWindowOpacity(0.0)
        self.show()
        self._orb.start()

        # Fade in
        self._fade_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_anim.setDuration(350)
        self._fade_anim.setStartValue(0.0)
        self._fade_anim.setEndValue(1.0)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade_anim.start()

        # Slide up
        self._pos_anim = QPropertyAnimation(self, b"pos", self)
        self._pos_anim.setDuration(350)
        self._pos_anim.setStartValue(start)
        self._pos_anim.setEndValue(target)
        self._pos_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._pos_anim.start()

        # Auto-dismiss
        self._dismiss_timer.start(self._AUTO_HIDE_MS)

    def show_response(self, response_text: str) -> None:
        """
        Update the popup message with the agent's response.
        Called from the Qt main thread when a conversation reply is ready.
        """
        if not self.isVisible():
            return
        # Truncate long responses for the popup
        display = response_text[:200]
        if len(response_text) > 200:
            display += "…"
        self._msg.setText(display)
        # Extend auto-dismiss to give user time to read
        self._dismiss_timer.stop()
        self._dismiss_timer.start(self._AUTO_HIDE_MS + 3000)

    def hide_popup(self) -> None:
        """Fade the popup out gracefully."""
        self._dismiss_timer.stop()
        self._orb.stop()

        self._fade_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_anim.setDuration(450)
        self._fade_anim.setStartValue(self.windowOpacity())
        self._fade_anim.setEndValue(0.0)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.InCubic)
        self._fade_anim.finished.connect(self.hide)
        self._fade_anim.start()

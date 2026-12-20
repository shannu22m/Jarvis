"""
JARVIS — System Tray Icon + Menu

Provides a persistent tray icon with:
  - A live status label (Idle / Listening / Speaking …)
  - Right-click context menu
  - Balloon notification on startup

The icon is rendered programmatically using QPainter (no external image file needed).
"""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from core.logger import get_logger

log = get_logger(__name__)


class SystemTray(QSystemTrayIcon):
    """
    System tray icon for JARVIS.

    Pass the JarvisApp instance so the tray can trigger quit.
    """

    def __init__(self, app, parent=None) -> None:
        super().__init__(parent)
        self._app = app

        self.setIcon(self._build_icon())
        self.setToolTip("JARVIS — Starting…")
        self._build_menu()

        self.activated.connect(self._on_activated)
        log.debug("System tray created")

    # ─── Icon ─────────────────────────────────────────────────────────────────

    def _build_icon(self) -> QIcon:
        """Render a 64×64 'J' icon programmatically."""
        size = 64
        px = QPixmap(size, size)
        px.fill(Qt.GlobalColor.transparent)

        p = QPainter(px)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Outer circle — dark navy
        p.setBrush(QColor(10, 15, 35))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(1, 1, 62, 62)

        # Inner ring — cyan/green
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QColor(0, 220, 130))
        p.drawEllipse(4, 4, 56, 56)

        # Letter "J"
        p.setPen(QColor(0, 255, 140))
        p.setFont(QFont("Consolas", 28, QFont.Weight.Bold))
        p.drawText(px.rect(), Qt.AlignmentFlag.AlignCenter, "J")

        p.end()
        return QIcon(px)

    # ─── Menu ─────────────────────────────────────────────────────────────────

    def _build_menu(self) -> None:
        menu = QMenu()

        # Status item (disabled — informational only)
        self._status_action = menu.addAction("● Idle")
        self._status_action.setEnabled(False)
        menu.addSeparator()

        # Actions
        menu.addAction("🖥  Open Dashboard", self._on_dashboard)
        self._mute_action = menu.addAction("🎤  Mute Microphone", self._on_toggle_mic)
        menu.addAction("⏹  Stop Speaking", self._on_interrupt)
        menu.addAction("⚙️  Settings", self._on_settings)
        menu.addSeparator()
        menu.addAction("✕  Quit JARVIS", self._app.quit_jarvis)

        self.setContextMenu(menu)

    # ─── Status Updates ───────────────────────────────────────────────────────

    def update_status(self, label: str) -> None:
        """
        Update the tray status label and tooltip.
        Called whenever StateManager emits a state-change event.
        """
        icons = {
            "Idle": "●",
            "Listening…": "🎤",
            "Thinking…": "🧠",
            "Speaking…": "🔊",
            "Executing…": "⚙️",
            "Error": "⚠️",
        }
        prefix = icons.get(label, "●")
        self._status_action.setText(f"{prefix}  {label}")
        self.setToolTip(f"JARVIS — {label}")

    # ─── Event Handlers ───────────────────────────────────────────────────────

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self._on_dashboard()

    def _on_dashboard(self) -> None:
        try:
            self._app.open_dashboard()
        except Exception as exc:
            log.info(f"Dashboard open: {exc}")

    def _on_toggle_mic(self) -> None:
        try:
            muted = self._app.toggle_microphone()
            self._mute_action.setText("🔇  Unmute Microphone" if muted else "🎤  Mute Microphone")
        except Exception as exc:
            log.warning(f"Toggle mic error: {exc}")

    def _on_interrupt(self) -> None:
        try:
            self._app.interrupt_speech()
        except Exception as exc:
            log.warning(f"Interrupt speech error: {exc}")

    def _on_settings(self) -> None:
        try:
            self._app.open_dashboard(section="settings")
        except Exception as exc:
            log.info(f"Settings open: {exc}")

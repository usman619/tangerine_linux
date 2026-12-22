from __future__ import annotations

import time
from typing import Callable

from PyQt6.QtCore import QObject
from PyQt6.QtGui import QAction, QColor
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from tangerine.config import CONFIG
from tangerine.settings import MODIFIER_LABELS, Settings
from tangerine.ui import desktop
from tangerine.ui.icons import VectorIconEngine, tray_icon
from tangerine.ui.preferences import AboutDialog, HelpDialog  # noqa: F401  (re-export)
from tangerine.ui.theme import MODE_TITLES, TOKENS, get_app_stylesheet, mode_color

MUTED = QColor(TOKENS.TEXT_SECONDARY)


def _ago(ts: float) -> str:
    s = int(time.time() - ts)
    if s < 60:
        return "just now"
    if s < 3600:
        return f"{s // 60} min ago"
    return f"{s // 3600} h ago"


class TangerineTray(QSystemTrayIcon):
    def __init__(self, app: QApplication, on_summon_callback: Callable[[str], None],
                 settings: Settings | None = None, *, on_preferences: Callable[[], None] | None = None,
                 on_help: Callable[[], None] | None = None, on_about: Callable[[], None] | None = None,
                 on_shelf: Callable[[], None] | None = None,
                 on_pause_changed: Callable[[bool], None] | None = None, runner: QObject | None = None):
        super().__init__(tray_icon(), app)
        self.app = app
        self.settings = settings or Settings()
        self.on_summon_callback = on_summon_callback
        self.runner = runner
        self._on_pause_changed = on_pause_changed

        self.menu = QMenu()
        self.menu.setStyleSheet(get_app_stylesheet())
        self.mode_actions: dict[str, QAction] = {}
        for mode, icon in (("CONVERT", "PNG"), ("TOOLS", "COMPRESS"), ("ACTIONS", "FLOAT")):
            act = QAction(self.menu)
            act.setIcon(VectorIconEngine.as_qicon(icon, 16, mode_color(mode)))
            act.triggered.connect(lambda _=False, m=mode: on_summon_callback(m))
            self.menu.addAction(act)
            self.mode_actions[mode] = act
        shelf = self.menu.addAction(VectorIconEngine.as_qicon("FLOAT", 16, MUTED), "Show Shelf")
        if on_shelf:
            shelf.triggered.connect(on_shelf)
        self.recent_menu = self.menu.addMenu(VectorIconEngine.as_qicon("RECENT", 16, MUTED), "Recent")
        self.recent_menu.setStyleSheet(get_app_stylesheet())
        self.menu.addSeparator()

        self.pause_action = self.menu.addAction(VectorIconEngine.as_qicon("PAUSE", 16, MUTED), "Pause Gestures")
        self.pause_action.setCheckable(True)
        self.pause_action.setChecked(not self.settings.prefs.gestures_enabled)
        self.pause_action.toggled.connect(self._toggle_pause)
        prefs = self.menu.addAction(VectorIconEngine.as_qicon("GEAR", 16, MUTED), "Preferences…")
        if on_preferences:
            prefs.triggered.connect(on_preferences)
        help_action = self.menu.addAction(VectorIconEngine.as_qicon("HELP", 16, MUTED), "How to Use")
        help_action.triggered.connect(on_help or (lambda: HelpDialog(self.settings).exec()))
        about = self.menu.addAction(VectorIconEngine.as_qicon("INFO", 16, MUTED), f"About {CONFIG.APP_NAME}")
        about.triggered.connect(on_about or (lambda: AboutDialog().exec()))
        self.menu.addSeparator()
        quit_action = self.menu.addAction(VectorIconEngine.as_qicon("CLOSE", 16, QColor(TOKENS.DANGER)), "Quit")
        quit_action.triggered.connect(app.quit)
        self.setContextMenu(self.menu)

        self.activated.connect(self._on_activated)
        self.menu.aboutToShow.connect(self._rebuild_recent)
        self.settings.changed.connect(self.refresh)
        self.refresh()

    # ---------------------------------------------------------------- state
    def refresh(self) -> None:
        p = self.settings.prefs
        for mode, act in self.mode_actions.items():
            act.setText(f"{MODE_TITLES[mode]} Wheel   ({MODIFIER_LABELS[p.key_for(mode)]})")
        paused = not p.gestures_enabled
        if self.pause_action.isChecked() != paused:
            self.pause_action.blockSignals(True)
            self.pause_action.setChecked(paused)
            self.pause_action.blockSignals(False)
        self.setIcon(tray_icon(muted=paused))
        keys = "/".join(MODIFIER_LABELS[p.key_for(m)] for m in ("CONVERT", "TOOLS", "ACTIONS"))
        state = "paused" if paused else f"drag a file, tap {keys}"
        self.setToolTip(f"{CONFIG.APP_NAME} — {state}")

    def _toggle_pause(self, paused: bool) -> None:
        self.settings.update(gestures_enabled=not paused)
        if self._on_pause_changed:
            self._on_pause_changed(paused)

    def _rebuild_recent(self) -> None:
        self.recent_menu.clear()
        history = getattr(self.runner, "history", []) if self.runner else []
        if not history:
            empty = self.recent_menu.addAction("Nothing yet")
            empty.setEnabled(False)
            return
        for entry in history:
            first = entry.outputs[0]
            extra = f" +{len(entry.outputs) - 1}" if len(entry.outputs) > 1 else ""
            act = self.recent_menu.addAction(f"{first.name}{extra}  —  {_ago(entry.when)}")
            act.setToolTip(entry.title)
            act.setEnabled(first.exists())
            act.triggered.connect(lambda _=False, outs=list(entry.outputs): desktop.reveal(outs))

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.MiddleClick):
            self.on_summon_callback("CONVERT")

    # kept for older callers
    def notify_success(self, outputs: list[str]) -> None:
        pass

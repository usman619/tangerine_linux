"""Non-blocking toasts. A task toast starts with a progress ring and turns into
the result (with Show in Folder / Open buttons) when the job finishes."""
from __future__ import annotations

from typing import Callable

from PyQt6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QCursor, QFont, QGuiApplication, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget

from tangerine.ui.icons import VectorIconEngine
from tangerine.ui.theme import TOKENS, get_app_stylesheet, ui_font

KIND_COLORS = {
    "info": QColor(TOKENS.INFO),
    "success": QColor(TOKENS.SUCCESS),
    "warning": QColor(TOKENS.WARNING),
    "error": QColor(TOKENS.DANGER),
    "progress": QColor(TOKENS.ACCENT_CONVERT),
}
KIND_ICONS = {"info": "INFO", "success": "CHECK", "warning": "ALERT", "error": "ERROR"}
WIDTH = 372
MARGIN = 18
GAP = 10

Action = tuple[str, Callable[[], None]]


class _StatusGlyph(QWidget):
    """Status icon; for 'progress' it draws a spinner or a filling ring."""

    def __init__(self, kind: str, color: QColor):
        super().__init__()
        self.setFixedSize(30, 30)
        self.kind, self.color = kind, color
        self.fraction: float | None = None
        self._angle = 0
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._spin)
        if kind == "progress":
            self._timer.start()

    def set_kind(self, kind: str, color: QColor) -> None:
        self.kind, self.color = kind, color
        if kind != "progress":
            self._timer.stop()
        self.update()

    def _spin(self) -> None:
        self._angle = (self._angle + 6) % 360
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QPointF(15, 15)
        if self.kind == "progress":
            rect = QRectF(4, 4, 22, 22)
            p.setPen(QPen(QColor(255, 255, 255, 35), 3))
            p.drawEllipse(rect)
            p.setPen(QPen(self.color, 3, cap=Qt.PenCapStyle.RoundCap))
            if self.fraction is None:
                p.drawArc(rect, -self._angle * 16, 100 * 16)
            else:
                p.drawArc(rect, 90 * 16, -int(360 * 16 * max(0.02, self.fraction)))
            return
        VectorIconEngine.draw(p, KIND_ICONS.get(self.kind, "INFO"), c, 24, self.color)


class Toast(QWidget):
    _stack: list["Toast"] = []
    cancel_requested = pyqtSignal()
    closed = pyqtSignal()

    def __init__(self, title: str, subtitle: str = "", kind: str = "info", *,
                 duration_ms: int = 4000, actions: list[Action] | None = None,
                 cancellable: bool = False, accent: QColor | None = None):
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.BypassWindowManagerHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setStyleSheet(get_app_stylesheet((accent or KIND_COLORS["progress"]).name()))
        self.setFixedWidth(WIDTH)

        self.kind = kind
        self._accent = accent or KIND_COLORS.get(kind, KIND_COLORS["info"])
        self._duration = duration_ms
        self._closing = False

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 12, 14)
        root.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(12)
        self.glyph = _StatusGlyph(kind, self._color())
        top.addWidget(self.glyph, 0, Qt.AlignmentFlag.AlignTop)

        text = QVBoxLayout()
        text.setSpacing(2)
        self.title_label = QLabel(title)
        self.title_label.setFont(ui_font(10.5, QFont.Weight.DemiBold))
        self.title_label.setWordWrap(True)
        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setObjectName("MutedLabel")
        self.subtitle_label.setWordWrap(True)
        self.subtitle_label.setVisible(bool(subtitle))
        self.subtitle_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        text.addWidget(self.title_label)
        text.addWidget(self.subtitle_label)
        top.addLayout(text, 1)

        self.close_btn = QPushButton()
        self.close_btn.setObjectName("GhostButton")
        self.close_btn.setIcon(VectorIconEngine.as_qicon("CLOSE", 14, QColor(TOKENS.TEXT_SECONDARY)))
        self.close_btn.setFixedSize(24, 24)
        self.close_btn.setToolTip("Dismiss")
        self.close_btn.clicked.connect(self._on_close_clicked)
        top.addWidget(self.close_btn, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(top)

        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setVisible(kind == "progress")
        root.addWidget(self.progress)

        self.actions_row = QHBoxLayout()
        self.actions_row.setSpacing(8)
        self.actions_row.addStretch()
        root.addLayout(self.actions_row)
        self._action_buttons: list[QPushButton] = []
        self._cancellable = cancellable
        if cancellable:
            self._set_actions([("Cancel", self._request_cancel)], keep_open=True)
        elif actions:
            self._set_actions(actions)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.dismiss)
        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setDuration(180)
        self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)

    # ---- public API -------------------------------------------------------
    def popup(self) -> "Toast":
        Toast._stack.append(self)
        self.adjustSize()
        self.setWindowOpacity(0.0)
        self.show()
        Toast._relayout()
        self._fade.stop()
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.start()
        if self.kind != "progress" and self._duration > 0:
            self._timer.start(self._duration)
        return self

    def set_progress(self, fraction: float | None, detail: str = "") -> None:
        if fraction is None:
            self.progress.setRange(0, 0)
        else:
            self.progress.setRange(0, 1000)
            self.progress.setValue(int(fraction * 1000))
        self.glyph.fraction = fraction
        self.glyph.update()
        if detail:
            self.subtitle_label.setText(detail)
            self.subtitle_label.setVisible(True)

    def finish(self, kind: str, title: str, subtitle: str = "", actions: list[Action] | None = None,
               duration_ms: int = 5000) -> None:
        self.kind = kind
        self._accent = KIND_COLORS.get(kind, KIND_COLORS["info"])
        self.glyph.set_kind(kind, self._color())
        self.title_label.setText(title)
        self.subtitle_label.setText(subtitle)
        self.subtitle_label.setVisible(bool(subtitle))
        self.progress.setVisible(False)
        self._set_actions(actions or [])
        self.layout().activate()
        self.adjustSize()
        Toast._relayout()
        self.update()
        self._duration = duration_ms
        if not self.underMouse():
            self._timer.start(duration_ms)

    def dismiss(self) -> None:
        if self._closing:
            return
        self._closing = True
        self._timer.stop()
        self._fade.stop()
        self._fade.setStartValue(self.windowOpacity())
        self._fade.setEndValue(0.0)
        self._fade.finished.connect(self.close)
        self._fade.start()

    # ---- internals --------------------------------------------------------
    def _color(self) -> QColor:
        return self._accent

    def _set_actions(self, actions: list[Action], keep_open: bool = False) -> None:
        for b in self._action_buttons:
            self.actions_row.removeWidget(b)
            b.deleteLater()
        self._action_buttons = []
        for i, (label, cb) in enumerate(actions):
            btn = QPushButton(label)
            if i == len(actions) - 1 and not keep_open:
                btn.setObjectName("PrimaryButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)

            def run(_=False, cb=cb, keep=keep_open):
                cb()
                if not keep:
                    self.dismiss()
            btn.clicked.connect(run)
            self.actions_row.addWidget(btn)
            btn.show()  # children added to a visible window are otherwise shown only later
            self._action_buttons.append(btn)

    def _request_cancel(self) -> None:
        for b in self._action_buttons:
            b.setEnabled(False)
            b.setText("Cancelling…")
        self.cancel_requested.emit()

    def _on_close_clicked(self) -> None:
        if self.kind == "progress" and self._cancellable:
            self._request_cancel()  # closing a running task's toast cancels it
        else:
            self.dismiss()

    def enterEvent(self, event) -> None:
        self._timer.stop()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if self.kind != "progress" and not self._closing and self._duration > 0:
            self._timer.start(max(1500, self._duration // 2))
        super().leaveEvent(event)

    def closeEvent(self, event) -> None:
        if self in Toast._stack:
            Toast._stack.remove(self)
        Toast._relayout()
        self.closed.emit()
        super().closeEvent(event)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(r, 14, 14)
        p.fillPath(path, QColor(22, 26, 38, 246))
        p.setPen(QPen(QColor(255, 255, 255, 28), 1))
        p.drawPath(path)
        # accent strip on the left
        strip = QPainterPath()
        strip.addRoundedRect(QRectF(r.left() + 5, r.top() + 14, 3, r.height() - 28), 1.5, 1.5)
        p.fillPath(strip, self._accent)

    @classmethod
    def _relayout(cls) -> None:
        live = [t for t in cls._stack if not t._closing or t.isVisible()]
        if not live:
            return
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        y = geo.bottom() - MARGIN
        for t in reversed(live):
            t.adjustSize()
            h = t.sizeHint().height()
            y -= h
            t.move(geo.right() - WIDTH - MARGIN, y)
            y -= GAP


# Backwards-compatible API -------------------------------------------------------
ToastNotification = Toast


def show_toast(message: str, parent=None, duration_ms: int = 3000, icon_type: str = "info",
               subtitle: str = "", actions: list[Action] | None = None) -> Toast:
    return Toast(message, subtitle, icon_type, duration_ms=duration_ms, actions=actions).popup()

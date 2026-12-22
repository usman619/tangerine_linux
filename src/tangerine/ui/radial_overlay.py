"""The radial wheel that blooms under the cursor."""
from __future__ import annotations

import math

from PyQt6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QFont,
    QBrush, QColor, QCursor, QFontMetricsF, QGuiApplication, QKeyEvent, QLinearGradient, QMouseEvent,
    QPainter, QPainterPath, QPen, QRadialGradient,
)
from PyQt6.QtWidgets import QFileDialog, QWidget

from tangerine.config import CONFIG
from tangerine.core.catalog import MODES, Slice, describe_selection, selection_kind, slices_for
from tangerine.settings import MODIFIER_LABELS
from tangerine.ui.icons import KIND_ICONS, VectorIconEngine
from tangerine.ui.theme import MODE_TITLES, mode_color, ui_font

W, H = CONFIG.WINDOW_WIDTH, CONFIG.WINDOW_HEIGHT
CX, CY = W / 2, 222.0
R_OUT, R_IN = CONFIG.OUTER_RADIUS, CONFIG.INNER_RADIUS
CAPTION_Y = 420.0
PILL_Y = 458.0
PILL_W, PILL_H, PILL_GAP = 124.0, 32.0, 8.0
HINT_Y = 500.0

FILE_FILTERS = {
    "CONVERT": "Files (*.png *.jpg *.jpeg *.webp *.heic *.avif *.tif *.tiff *.bmp *.gif *.svg "
               "*.mp4 *.mov *.mkv *.webm *.avi *.mp3 *.wav *.flac *.ogg *.m4a *.opus *.pdf *.docx "
               "*.odt *.rtf *.md *.txt *.html *.epub *.xlsx *.ods *.pptx *.odp *.srt *.vtt *.csv "
               "*.tsv *.json *.zip *.tar.gz *.tgz);;All files (*)",
    "TOOLS": "Files (*.png *.jpg *.jpeg *.webp *.heic *.avif *.tif *.tiff *.bmp *.mp4 *.mov *.mkv "
             "*.webm *.avi *.mp3 *.wav *.flac *.ogg *.m4a *.pdf *.zip *.tar *.tar.gz *.tgz);;All files (*)",
    "ACTIONS": "All files (*)",
}


class RadialDropOverlay(QWidget):
    activated = pyqtSignal(list, str, str)      # files, mode, slice key
    visibility_changed = pyqtSignal(bool)
    action_completed = pyqtSignal(list)         # kept for older integrations

    def __init__(self, modifier_labels: dict[str, str] | None = None):
        super().__init__()
        self.current_mode = "CONVERT"
        self.hovered_index = -1
        self.hovered_pill = -1
        self._files: list[str] = []
        self._slices: list[Slice] = slices_for("CONVERT", [])
        self._open_progress = 0.0
        self._hover_weights: list[float] = [0.0] * len(self._slices)
        self.modifier_labels = modifier_labels or {"CONVERT": "Shift", "TOOLS": "Alt", "ACTIONS": "Ctrl"}

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(self._tick_animation)

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool | Qt.WindowType.BypassWindowManagerHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.resize(W, H)

    # --------------------------------------------------------------- compat
    @property
    def _active_targets(self) -> tuple[str, ...]:
        return tuple(s.key for s in self._slices)

    @property
    def _dragged_files(self) -> list[str]:
        return self._files

    # ---------------------------------------------------------------- state
    def set_modifier_labels(self, labels: dict[str, str]) -> None:
        self.modifier_labels = dict(labels)
        self.update()

    def _refresh_targets(self) -> None:
        old = [s.key for s in self._slices]
        self._slices = slices_for(self.current_mode, self._files)
        if [s.key for s in self._slices] != old:
            self._hover_weights = [0.0] * len(self._slices)
            self.hovered_index = -1

    def set_mode(self, mode: str) -> None:
        if mode not in MODES or mode == self.current_mode:
            return
        self.current_mode = mode
        self._refresh_targets()
        self._kick()

    def summon(self, mode: str = "CONVERT", files: list[str] | None = None) -> None:
        was_visible = self.isVisible()
        if files is not None:
            self._files = list(files)
        self.current_mode = mode if mode in MODES else "CONVERT"
        self._refresh_targets()
        if not was_visible:
            self._place_at_cursor()
            self.hovered_index = -1
            self._open_progress = 0.2
            self.show()
            self.raise_()
            self.activateWindow()
            self.setFocus()
            self.visibility_changed.emit(True)
        self._kick()

    def _place_at_cursor(self) -> None:
        pos = QCursor.pos()
        x, y = int(pos.x() - CX), int(pos.y() - CY)
        screen = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
        if screen is not None:
            g = screen.geometry()
            x = min(max(g.left(), x), g.right() - W + 1)
            y = min(max(g.top(), y), g.bottom() - H + 1)
        self.move(x, y)

    def hideEvent(self, event) -> None:
        self._anim_timer.stop()
        self._files = []
        self.hovered_pill = -1
        self.visibility_changed.emit(False)
        super().hideEvent(event)

    def _kick(self) -> None:
        if not self._anim_timer.isActive():
            self._anim_timer.start()
        self.update()

    # ------------------------------------------------------------- geometry
    def _span(self) -> float:
        return 360.0 / max(1, len(self._slices))

    def _start_deg(self, i: int) -> float:
        """Screen-space degrees (0 = 3 o'clock, clockwise). Slice 0 is centred at 12 o'clock."""
        return -90.0 - self._span() / 2.0 + i * self._span()

    def _get_sector_at(self, pos: QPoint | QPointF) -> int:
        if not self._slices:
            return -1
        dx, dy = pos.x() - CX, pos.y() - CY
        dist = math.hypot(dx, dy)
        if dist < R_IN - 6 or dist > R_OUT + 22:
            return -1
        rel = (math.degrees(math.atan2(dy, dx)) + 90.0 + self._span() / 2.0) % 360.0
        return min(len(self._slices) - 1, int(rel // self._span()))

    def _pill_rect(self, i: int) -> QRectF:
        total = 3 * PILL_W + 2 * PILL_GAP
        left = CX - total / 2 + i * (PILL_W + PILL_GAP)
        return QRectF(left, PILL_Y - PILL_H / 2, PILL_W, PILL_H)

    def _pill_at(self, pos: QPoint | QPointF) -> int:
        for i in range(3):
            if self._pill_rect(i).adjusted(-3, -3, 3, 3).contains(QPointF(pos)):
                return i
        return -1

    def _on_wheel_area(self, pos: QPoint | QPointF) -> bool:
        return math.hypot(pos.x() - CX, pos.y() - CY) <= R_OUT + 24

    # ---------------------------------------------------------------- input
    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        n = len(self._slices)
        if key == Qt.Key.Key_Escape:
            self.hide()
        elif key in (Qt.Key.Key_Right, Qt.Key.Key_Down) and n:
            self.hovered_index = (self.hovered_index + 1) % n
        elif key in (Qt.Key.Key_Left, Qt.Key.Key_Up) and n:
            self.hovered_index = (self.hovered_index - 1) % n if self.hovered_index >= 0 else n - 1
        elif key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            step = -1 if key == Qt.Key.Key_Backtab else 1
            self.set_mode(MODES[(MODES.index(self.current_mode) + step) % 3])
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) and 0 <= self.hovered_index < n:
            self._activate(self.hovered_index)
        elif Qt.Key.Key_1 <= key <= Qt.Key.Key_9 and key - Qt.Key.Key_1 < n:
            self._activate(key - Qt.Key.Key_1)
        else:
            super().keyPressEvent(event)
            return
        self._kick()
        event.accept()

    def focusNextPrevChild(self, _next: bool) -> bool:
        return False  # keep Tab for switching wheels

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        idx = self._get_sector_at(event.position())
        pill = self._pill_at(event.position())
        if idx != self.hovered_index or pill != self.hovered_pill:
            self.hovered_index, self.hovered_pill = idx, pill
            self.setCursor(Qt.CursorShape.PointingHandCursor if idx >= 0 or pill >= 0
                           else Qt.CursorShape.ArrowCursor)
            self._kick()

    def leaveEvent(self, event) -> None:
        self.hovered_index, self.hovered_pill = -1, -1
        self._kick()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            if event.button() == Qt.MouseButton.RightButton:
                self.hide()
            return
        pos = event.position()
        pill = self._pill_at(pos)
        if pill >= 0:
            self.set_mode(MODES[pill])
            return
        idx = self._get_sector_at(pos)
        if idx >= 0:
            self._activate(idx)
        elif not self._on_wheel_area(pos) or math.hypot(pos.x() - CX, pos.y() - CY) < R_IN - 6:
            self.hide()  # click on the hub or outside the wheel dismisses it

    def _activate(self, idx: int) -> None:
        if not (0 <= idx < len(self._slices)):
            return
        sl, mode, files = self._slices[idx], self.current_mode, list(self._files)
        self.hide()
        if not files:
            files, _ = QFileDialog.getOpenFileNames(
                None, f"Choose files — {sl.verb.rstrip('…')}", "", FILE_FILTERS.get(mode, "All files (*)"))
            if not files:
                return
        QTimer.singleShot(0, lambda: self.activated.emit(files, mode, sl.key))

    # ------------------------------------------------------------ drag/drop
    def dragEnterEvent(self, event) -> None:
        if not event.mimeData().hasUrls():
            event.ignore()
            return
        files = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if files != self._files:
            self._files = files
            self._refresh_targets()
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
        self._kick()

    def dragMoveEvent(self, event) -> None:
        pos = event.position()
        pill = self._pill_at(pos)
        if pill >= 0 and MODES[pill] != self.current_mode:
            self.set_mode(MODES[pill])  # hovering a mode pill switches wheels (no keyboard needed)
        idx = self._get_sector_at(pos)
        if idx != self.hovered_index or pill != self.hovered_pill:
            self.hovered_index, self.hovered_pill = idx, pill
            self._kick()
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()

    def dragLeaveEvent(self, event) -> None:
        self.hovered_index, self.hovered_pill = -1, -1
        self._kick()

    def dropEvent(self, event) -> None:
        idx = self._get_sector_at(event.position())
        files = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        # Always report a *copy*: with Shift held the source proposes a move, and accepting a
        # move would let the file manager delete the original.
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
        if idx < 0 or not files:
            if not self._on_wheel_area(event.position()):
                self.hide()
            return
        sl, mode = self._slices[idx], self.current_mode
        self.hide()
        # Defer: dialogs must not run inside dropEvent or the source app stalls waiting
        # for the drop to finish.
        QTimer.singleShot(0, lambda: self.activated.emit(files, mode, sl.key))

    # ------------------------------------------------------------ animation
    def _tick_animation(self) -> None:
        busy = False
        if self._open_progress < 1.0:
            self._open_progress = min(1.0, self._open_progress + (1.0 - self._open_progress) * 0.3 + 0.02)
            busy = True
        if len(self._hover_weights) != len(self._slices):
            self._hover_weights = [0.0] * len(self._slices)
        for i in range(len(self._slices)):
            goal = 1.0 if i == self.hovered_index else 0.0
            cur = self._hover_weights[i]
            if abs(goal - cur) > 0.01:
                self._hover_weights[i] = cur + (goal - cur) * 0.28
                busy = True
            else:
                self._hover_weights[i] = goal
        if not busy:
            self._anim_timer.stop()
        self.update()

    # -------------------------------------------------------------- painting
    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        accent = mode_color(self.current_mode)
        ease = self._open_progress

        p.save()
        p.setOpacity(min(1.0, 0.25 + ease))
        scale = 0.86 + 0.14 * ease
        p.translate(CX, CY)
        p.scale(scale, scale)
        p.translate(-CX, -CY)
        self._paint_casing(p, accent)
        if self._slices:
            for i, sl in enumerate(self._slices):
                self._paint_slice(p, i, sl, accent)
        self._paint_hub(p, accent)
        p.restore()

        p.setOpacity(min(1.0, ease * 1.4))
        self._paint_caption(p, accent)
        self._paint_pills(p)
        self._paint_hint(p)

    def _paint_casing(self, p: QPainter, accent: QColor) -> None:
        c = QPointF(CX, CY)
        glow = QRadialGradient(c, R_OUT + 36)
        glow.setColorAt(0.0, QColor(0, 0, 0, 0))
        glow.setColorAt(0.35, QColor(11, 13, 19, 130))
        glow.setColorAt(0.78, QColor(11, 13, 19, 170))
        glow.setColorAt(0.92, QColor(accent.red(), accent.green(), accent.blue(), 46))
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(glow))
        p.drawEllipse(c, R_OUT + 36, R_OUT + 36)

        outer, inner = R_OUT + 7, R_IN - 5
        ring = QPainterPath()
        ring.addEllipse(c, outer, outer)
        hole = QPainterPath()
        hole.addEllipse(c, inner, inner)
        ring = ring.subtracted(hole)
        fill = QLinearGradient(CX - outer, CY - outer, CX + outer, CY + outer)
        fill.setColorAt(0.0, QColor(255, 255, 255, 42))
        fill.setColorAt(0.45, QColor(18, 21, 30, 170))
        fill.setColorAt(1.0, QColor(11, 13, 19, 210))
        rim = QLinearGradient(CX - outer, CY - outer, CX + outer, CY + outer)
        rim.setColorAt(0.0, QColor(255, 255, 255, 115))
        rim.setColorAt(0.5, QColor(255, 255, 255, 28))
        rim.setColorAt(1.0, QColor(255, 255, 255, 60))
        p.setBrush(QBrush(fill))
        p.setPen(QPen(QBrush(rim), 1.2))
        p.drawPath(ring)

    def _paint_slice(self, p: QPainter, i: int, sl: Slice, accent: QColor) -> None:
        w = self._hover_weights[i] if i < len(self._hover_weights) else 0.0
        ok = sl.available
        gap = CONFIG.SLICE_GAP_DEG if len(self._slices) > 1 else 0.0
        r_out, r_in = R_OUT + 14.0 * w, R_IN + 2.5 * w
        start = self._start_deg(i) + gap / 2.0
        span = self._span() - gap

        outer_rect = QRectF(CX - r_out, CY - r_out, r_out * 2, r_out * 2)
        inner_rect = QRectF(CX - r_in, CY - r_in, r_in * 2, r_in * 2)
        path = QPainterPath()
        if len(self._slices) == 1:
            path.addEllipse(outer_rect)
            hole = QPainterPath()
            hole.addEllipse(inner_rect)
            path = path.subtracted(hole)
        else:
            path.arcMoveTo(outer_rect, -start)
            path.arcTo(outer_rect, -start, -span)
            path.arcTo(inner_rect, -start - span, span)
            path.closeSubpath()

        mid = math.radians(start + span / 2.0)
        mid_r = (r_in + r_out) / 2.0
        sx, sy = CX + mid_r * math.cos(mid), CY + mid_r * math.sin(mid)
        if len(self._slices) == 1:
            sx, sy = CX, CY - mid_r

        tint = accent if ok else QColor(84, 88, 102)
        grad = QLinearGradient(sx - 45, sy - 45, sx + 45, sy + 45)
        if w > 0.01:
            ar, ag, ab = tint.red(), tint.green(), tint.blue()
            grad.setColorAt(0.0, QColor(255, 255, 255, int((90 + 115 * w) if ok else (60 + 40 * w))))
            grad.setColorAt(0.22, QColor(int(45 + (min(255, ar + 40) - 45) * w),
                                         int(50 + (min(255, ag + 40) - 50) * w),
                                         int(66 + (min(255, ab + 40) - 66) * w), int(175 + 65 * w)))
            grad.setColorAt(1.0, QColor(int(20 + (ar - 20) * w), int(23 + (ag - 23) * w),
                                        int(34 + (ab - 34) * w), int(185 + 60 * w)))
        else:
            grad.setColorAt(0.0, QColor(255, 255, 255, 58 if ok else 30))
            grad.setColorAt(0.25, QColor(30, 35, 48, 165))
            grad.setColorAt(1.0, QColor(16, 19, 27, 190))
        border = QLinearGradient(sx - 50, sy - 50, sx + 50, sy + 50)
        border.setColorAt(0.0, QColor(255, 255, 255, int(130 + 120 * w)))
        border.setColorAt(0.5, QColor(tint.red(), tint.green(), tint.blue(), int(40 + 170 * w)))
        border.setColorAt(1.0, QColor(255, 255, 255, int(28 + 75 * w)))
        p.setBrush(QBrush(grad))
        p.setPen(QPen(QBrush(border), 1.2 + 1.1 * w))
        p.drawPath(path)

        alpha = int(200 + 55 * w) if ok else int(110 + 60 * w)
        VectorIconEngine.draw(p, sl.icon_name, QPointF(sx, sy - 10), 19.0 + 2.0 * w,
                              QColor(255, 255, 255, alpha))
        if not ok:  # small "needs install" badge
            bx, by = sx + 11, sy - 19
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(245, 158, 11, 230))
            p.drawEllipse(QPointF(bx, by), 5.5, 5.5)
            p.setPen(QPen(QColor(20, 20, 20), 1.6, cap=Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(bx, by - 2.6), QPointF(bx, by + 0.6))
            p.drawPoint(QPointF(bx, by + 2.8))

        font = ui_font(7.6 if len(sl.label) > 8 else 8, QFont.Weight.Bold, 0.7)
        p.setFont(font)
        box = QRectF(sx - 48, sy + 3, 96, 20)
        p.setPen(QColor(0, 0, 0, 150))
        p.drawText(box.translated(0.8, 0.8), Qt.AlignmentFlag.AlignCenter, sl.label)
        p.setPen(QColor(243, 244, 246, int(215 + 40 * w)) if ok else QColor(190, 194, 204, int(190 + 50 * w)))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, sl.label)


    def _paint_hub(self, p: QPainter, accent: QColor) -> None:
        hub_r = R_IN - 8
        rect = QRectF(CX - hub_r, CY - hub_r, hub_r * 2, hub_r * 2)
        g = QRadialGradient(QPointF(CX - hub_r * 0.35, CY - hub_r * 0.35), hub_r * 1.35)
        g.setColorAt(0.0, QColor(65, 72, 95, 228))
        g.setColorAt(0.45, QColor(20, 24, 34, 240))
        g.setColorAt(1.0, QColor(11, 13, 19, 250))
        rim = QLinearGradient(CX - hub_r, CY - hub_r, CX + hub_r, CY + hub_r)
        rim.setColorAt(0.0, QColor(255, 255, 255, 195))
        rim.setColorAt(0.5, QColor(accent.red(), accent.green(), accent.blue(), 175))
        rim.setColorAt(1.0, QColor(255, 255, 255, 55))
        p.setBrush(QBrush(g))
        p.setPen(QPen(QBrush(rim), 1.8))
        p.drawEllipse(rect)
        lens = QRectF(CX - hub_r * 0.78, CY - hub_r * 0.82, hub_r * 1.56, hub_r * 0.95)
        lg = QLinearGradient(CX, lens.top(), CX, lens.bottom())
        lg.setColorAt(0.0, QColor(255, 255, 255, 60))
        lg.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setBrush(QBrush(lg))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(lens)

        text_rect = QRectF(CX - hub_r + 4, CY + 5, hub_r * 2 - 8, 16)
        if 0 <= self.hovered_index < len(self._slices):
            sl = self._slices[self.hovered_index]
            VectorIconEngine.draw(p, sl.icon_name, QPointF(CX, CY - 11), 22.0,
                                  accent.lighter(135) if sl.available else QColor(200, 200, 206))
            label = sl.label
        elif self._files:
            kind = selection_kind(self._files)
            VectorIconEngine.draw(p, KIND_ICONS.get(kind, "FILE"), QPointF(CX, CY - 11), 22.0,
                                  QColor(230, 233, 240))
            label = str(len(self._files)) if len(self._files) > 1 else MODE_TITLES[self.current_mode].upper()
        else:
            VectorIconEngine.draw(p, "TANGERINE", QPointF(CX, CY - 11), 22.0, accent.lighter(120))
            label = MODE_TITLES[self.current_mode].upper()
        p.setFont(ui_font(8, QFont.Weight.Bold, 0.8))
        p.setPen(QColor(255, 255, 255, 240))
        p.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, label)

    def _caption(self) -> tuple[str, bool]:
        """(text, is_warning)"""
        if 0 <= self.hovered_index < len(self._slices):
            sl = self._slices[self.hovered_index]
            if not sl.available:
                return sl.missing_hint.replace(". Install with: ", " — "), True
            return sl.verb, False
        if not self._slices:
            others = [MODE_TITLES[m] for m in MODES if m != self.current_mode and slices_for(m, self._files)]
            alt = f" — try {' or '.join(others)}" if others else ""
            return f"No {MODE_TITLES[self.current_mode].lower()} for {describe_selection(self._files)}{alt}", False
        if self._files:
            return f"{describe_selection(self._files)}  ·  drop on a slice", False
        return "Click a slice to choose files, or drag files onto it", False

    def _paint_caption(self, p: QPainter, accent: QColor) -> None:
        text, warn = self._caption()
        font = ui_font(9.5, QFont.Weight.DemiBold)
        fm = QFontMetricsF(font)
        text = fm.elidedText(text, Qt.TextElideMode.ElideMiddle, W - 40)
        tw = fm.horizontalAdvance(text) + 26
        box = QRectF(CX - tw / 2, CAPTION_Y - 13, tw, 26)
        p.setPen(QPen(QColor(255, 255, 255, 30), 1))
        p.setBrush(QColor(14, 16, 24, 225))
        p.drawRoundedRect(box, 13, 13)
        p.setFont(font)
        p.setPen(QColor(252, 211, 77) if warn else QColor(236, 238, 243))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def _paint_pills(self, p: QPainter) -> None:
        for i, mode in enumerate(MODES):
            r = self._pill_rect(i)
            col = mode_color(mode)
            active = mode == self.current_mode
            hover = i == self.hovered_pill
            if active:
                p.setBrush(QColor(col.red(), col.green(), col.blue(), 215))
                p.setPen(QPen(col.lighter(130), 1.2))
            else:
                p.setBrush(QColor(18, 21, 30, 235 if hover else 215))
                p.setPen(QPen(QColor(col.red(), col.green(), col.blue(), 160 if hover else 70), 1.2))
            p.drawRoundedRect(r, PILL_H / 2, PILL_H / 2)

            key = self.modifier_labels.get(mode, "")
            kfont = ui_font(7.2, QFont.Weight.Bold, 0.5)
            kfm = QFontMetricsF(kfont)
            kw = kfm.horizontalAdvance(key.upper()) + 10
            title = MODE_TITLES[mode]
            tfont = ui_font(9, QFont.Weight.DemiBold)
            tw = QFontMetricsF(tfont).horizontalAdvance(title)
            left = r.center().x() - (kw + 6 + tw) / 2
            kbox = QRectF(left, r.center().y() - 8, kw, 16)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 70) if active else QColor(255, 255, 255, 22))
            p.drawRoundedRect(kbox, 4, 4)
            p.setFont(kfont)
            p.setPen(QColor(255, 255, 255, 235 if active else 170))
            p.drawText(kbox, Qt.AlignmentFlag.AlignCenter, key.upper())
            p.setFont(tfont)
            p.setPen(QColor(255, 255, 255) if active else QColor(200, 204, 214))
            p.drawText(QRectF(kbox.right() + 6, r.top(), tw + 4, r.height()),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, title)

    def _paint_hint(self, p: QPainter) -> None:
        if self._files:
            text = "Tap a modifier or hover a pill to switch  ·  Esc to cancel"
        else:
            text = "←→ choose  ·  Enter run  ·  Tab switch  ·  Esc close"
        font = ui_font(8)
        p.setFont(font)
        fm = QFontMetricsF(font)
        tw = fm.horizontalAdvance(text) + 20
        box = QRectF(CX - tw / 2, HINT_Y - 10, tw, 20)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(14, 16, 24, 170))
        p.drawRoundedRect(box, 10, 10)
        p.setPen(QColor(190, 195, 206, 220))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)


def modifier_labels_from(prefs) -> dict[str, str]:
    return {m: MODIFIER_LABELS.get(prefs.key_for(m), "") for m in MODES}

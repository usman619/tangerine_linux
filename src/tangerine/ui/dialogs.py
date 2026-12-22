"""Option dialogs shown before a tool runs (Compress, Resize, Trim)."""
from __future__ import annotations

import io
import tempfile
import threading
from pathlib import Path
from typing import Any

from PyQt6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QCursor, QGuiApplication, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QRadioButton, QSlider, QSpinBox, QStackedWidget, QVBoxLayout, QWidget,
)

from tangerine.core.catalog import KIND_NAMES, selection_kind
from tangerine.ui.icons import VectorIconEngine
from tangerine.ui.theme import TOKENS, get_app_stylesheet, ui_font

# Re-exported for older imports (`from tangerine.ui.dialogs import show_toast`)
from tangerine.ui.toast import ToastNotification, show_toast  # noqa: F401


def human_size(n: float) -> str:
    from tangerine.core.dispatcher import human_size as hs

    return hs(n)


def fmt_time(sec: float, decimals: bool = True) -> str:
    sec = max(0.0, sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    body = f"{int(m):02d}:{s:04.1f}" if decimals else f"{int(m):02d}:{int(s):02d}"
    return f"{int(h)}:{body}" if h >= 1 else body


def parse_time(text: str) -> float | None:
    """'1:02.5' → 62.5, '75' → 75.0, '1:00:00' → 3600."""
    try:
        parts = [float(x) for x in text.strip().split(":")]
    except ValueError:
        return None
    if not parts or len(parts) > 3:
        return None
    total = 0.0
    for part in parts:
        total = total * 60 + part
    return total


class _Signal(QObject):
    ready = pyqtSignal(object)


# ======================================================================= base
class Segmented(QWidget):
    """A row of mutually exclusive buttons (like a macOS segmented control)."""
    changed = pyqtSignal(int)

    def __init__(self, labels: list[str], index: int = 0):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        for i, text in enumerate(labels):
            b = QPushButton(text)
            b.setObjectName("Segment")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            radius = []
            if i == 0:
                radius.append("border-top-left-radius: 6px; border-bottom-left-radius: 6px;")
            if i == len(labels) - 1:
                radius.append("border-top-right-radius: 6px; border-bottom-right-radius: 6px;")
            if i > 0:
                radius.append("border-left: none;")
            b.setStyleSheet("QPushButton#Segment {" + " ".join(radius) + "}")
            self.group.addButton(b, i)
            row.addWidget(b)
        self.group.button(index).setChecked(True)
        self.group.idClicked.connect(self.changed.emit)

    def index(self) -> int:
        return self.group.checkedId()

    def set_index(self, i: int) -> None:
        self.group.button(i).setChecked(True)
        self.changed.emit(i)


def chip(text: str, tooltip: str = "") -> QPushButton:
    b = QPushButton(text)
    b.setObjectName("Chip")
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if tooltip:
        b.setToolTip(tooltip)
    return b


def section_title(text: str) -> QLabel:
    lbl = QLabel(text.upper())
    lbl.setObjectName("SectionTitle")
    return lbl


def file_summary(files: list[str]) -> str:
    paths = [Path(f) for f in files if Path(f).exists()]
    if not paths:
        return ""
    total = sum(p.stat().st_size for p in paths if p.is_file())
    if len(paths) == 1:
        return f"{paths[0].name} · {human_size(total)}"
    _, many = KIND_NAMES.get(selection_kind([str(p) for p in paths]), ("file", "files"))
    return f"{len(paths)} {many} · {human_size(total)} total"


class IconBadge(QWidget):
    def __init__(self, icon: str, color: QColor, size: int = 40):
        super().__init__()
        self.icon, self.color = icon, color
        self.setFixedSize(size, size)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        bg = QColor(self.color)
        bg.setAlpha(40)
        p.setBrush(bg)
        p.setPen(QPen(QColor(self.color.red(), self.color.green(), self.color.blue(), 120), 1))
        p.drawRoundedRect(r, 10, 10)
        VectorIconEngine.draw(p, self.icon, r.center(), r.width() * 0.55, self.color.lighter(120))


class ToolDialog(QDialog):
    """Header (icon, title, file summary) · body · footer (hint, Cancel, primary)."""

    def __init__(self, title: str, icon: str, files: list[str] | None = None,
                 accent: str = TOKENS.ACCENT_TOOLS, primary_text: str = "Apply"):
        super().__init__()
        self.files = [str(f) for f in (files or [])]
        self.setWindowTitle(title)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint)
        self.setStyleSheet(get_app_stylesheet(accent))
        self.setWindowIcon(VectorIconEngine.as_qicon(icon, 32, QColor(accent)))
        self.setMinimumWidth(420)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(16)

        header = QHBoxLayout()
        header.setSpacing(12)
        header.addWidget(IconBadge(icon, QColor(accent)))
        titles = QVBoxLayout()
        titles.setSpacing(2)
        t = QLabel(title)
        t.setObjectName("TitleLabel")
        titles.addWidget(t)
        summary = file_summary(self.files)
        self.summary_label = QLabel(summary or "No files selected")
        self.summary_label.setObjectName("MutedLabel")
        titles.addWidget(self.summary_label)
        header.addLayout(titles, 1)
        root.addLayout(header)

        self.body = QVBoxLayout()
        self.body.setSpacing(12)
        root.addLayout(self.body)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        self.hint = QLabel("")
        self.hint.setObjectName("HintLabel")
        self.hint.setWordWrap(True)
        footer.addWidget(self.hint, 1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        self.primary = QPushButton(primary_text)
        self.primary.setObjectName("PrimaryButton")
        self.primary.setDefault(True)
        self.primary.clicked.connect(self.accept)
        footer.addWidget(cancel)
        footer.addWidget(self.primary)
        root.addLayout(footer)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.adjustSize()
        pos = QCursor.pos()
        screen = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            x = min(max(geo.left() + 12, pos.x() - self.width() // 2), geo.right() - self.width() - 12)
            y = min(max(geo.top() + 12, pos.y() - self.height() // 3), geo.bottom() - self.height() - 12)
            self.move(x, y)
        self.raise_()
        self.activateWindow()

    def options(self) -> dict[str, Any]:
        return {}


# =================================================================== compress
class CompressDialog(ToolDialog):
    IMAGE_PRESETS = [("High", 85), ("Balanced", 70), ("Small", 50)]
    MAX_EDGES = [("Original size", 0), ("3840 px · 4K", 3840), ("2560 px", 2560),
                 ("1920 px · Full HD", 1920), ("1280 px", 1280), ("800 px", 800)]
    VIDEO_PRESETS = [
        ("high", "High quality", "Looks the same, ~30–50% smaller"),
        ("balanced", "Balanced", "Good for sharing and uploads"),
        ("small", "Smallest", "720p — for chat apps and email"),
    ]
    PDF_PRESETS = [
        ("print", "Print", "300 dpi images, best quality"),
        ("ebook", "E-book", "150 dpi images, good balance"),
        ("screen", "Screen", "72 dpi images, smallest file"),
    ]
    AUDIO_BITRATES = ["192k", "128k", "96k", "64k"]

    def __init__(self, file_paths: list[str] | None = None):
        files = file_paths or []
        super().__init__("Compress", "COMPRESS", files, primary_text="Compress")
        self.kind = selection_kind(files) if files else "image"
        self._estimate_gen = 0
        self._estimate_signal = _Signal()
        self._estimate_signal.ready.connect(self._show_estimate)

        if self.kind == "video":
            self._build_choice(self.VIDEO_PRESETS, 1, "Output is an MP4 (H.264) next to the original.")
        elif self.kind == "pdf":
            self._build_choice(self.PDF_PRESETS, 1, "Uses Ghostscript. Text stays sharp; images are resampled.")
        elif self.kind == "audio":
            self.body.addWidget(section_title("Bitrate"))
            self.bitrate = Segmented([b.replace("k", " kbps") for b in self.AUDIO_BITRATES], 1)
            self.body.addWidget(self.bitrate)
            self.hint.setText("WAV / FLAC become MP3. Lower bitrate = smaller file.")
        else:
            self._build_image()

    # -- image ---------------------------------------------------------------
    def _build_image(self) -> None:
        row = QHBoxLayout()
        row.addWidget(section_title("Quality"))
        row.addStretch()
        self.val_label = QLabel()
        self.val_label.setObjectName("ValueLabel")
        row.addWidget(self.val_label)
        self.body.addLayout(row)

        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(10, 95)
        self.slider.setValue(70)
        self.body.addWidget(self.slider)

        chips = QHBoxLayout()
        chips.setSpacing(6)
        for label, value in self.IMAGE_PRESETS:
            b = chip(f"{label} · {value}")
            b.clicked.connect(lambda _=False, v=value: self.slider.setValue(v))
            chips.addWidget(b)
        chips.addStretch()
        self.body.addLayout(chips)

        self.body.addWidget(section_title("Maximum size"))
        self.max_edge = QComboBox()
        for label, value in self.MAX_EDGES:
            self.max_edge.addItem(label, value)
        self.body.addWidget(self.max_edge)

        self.estimate = QLabel(" ")
        self.estimate.setObjectName("MutedLabel")
        self.body.addWidget(self.estimate)
        self.hint.setText("JPG, PNG, WEBP and AVIF keep their format; others become JPG.")

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(220)
        self._debounce.timeout.connect(self._start_estimate)
        self.slider.valueChanged.connect(self._on_quality)
        self.max_edge.currentIndexChanged.connect(lambda _: self._debounce.start())
        self._on_quality(self.slider.value())

    def _on_quality(self, value: int) -> None:
        desc = "High" if value >= 80 else "Balanced" if value >= 55 else "Small"
        self.val_label.setText(f"{value}  ·  {desc}")
        if hasattr(self, "_debounce"):
            self._debounce.start()

    def _start_estimate(self) -> None:
        if not self.files:
            return
        src = Path(self.files[0])
        if not src.is_file():
            return
        self._estimate_gen += 1
        gen, quality, edge = self._estimate_gen, self.slider.value(), self.max_edge.currentData()
        self.estimate.setText("Estimating…")

        def work():
            from tangerine.core.image_worker import ImageWorker

            try:
                buf = io.BytesIO()
                ImageWorker.compress(src, buf, quality, edge or None, target=ImageWorker.compress_format(src))
                self._estimate_signal.ready.emit((gen, src.stat().st_size, buf.tell()))
            except Exception:
                self._estimate_signal.ready.emit((gen, 0, 0))
        threading.Thread(target=work, daemon=True).start()

    def _show_estimate(self, payload: tuple[int, int, int]) -> None:
        gen, before, after = payload
        if gen != self._estimate_gen:
            return
        if not before or not after:
            self.estimate.setText("")
            return
        name = Path(self.files[0]).name
        many = f" (first of {len(self.files)})" if len(self.files) > 1 else ""
        if after >= before:
            self.estimate.setText(f"{name}{many}: already about as small as it gets")
        else:
            pct = 100 * (before - after) / before
            self.estimate.setText(f"{name}{many}: {human_size(before)} → ≈ {human_size(after)}  (−{pct:.0f}%)")

    # -- video / pdf -------------------------------------------------------------
    def _build_choice(self, presets: list[tuple[str, str, str]], default: int, hint: str) -> None:
        self.body.addWidget(section_title("Preset"))
        self.choice = QButtonGroup(self)
        self._choice_keys = []
        for i, (key, label, desc) in enumerate(presets):
            card = QFrame()
            card.setObjectName("Section")
            lay = QHBoxLayout(card)
            lay.setContentsMargins(12, 10, 12, 10)
            rb = QRadioButton(label)
            self.choice.addButton(rb, i)
            self._choice_keys.append(key)
            d = QLabel(desc)
            d.setObjectName("MutedLabel")
            lay.addWidget(rb)
            lay.addStretch()
            lay.addWidget(d)
            card.mousePressEvent = lambda _e, b=rb: b.setChecked(True)  # whole card is clickable
            self.body.addWidget(card)
        self.choice.button(default).setChecked(True)
        self.hint.setText(hint)

    # -- result ------------------------------------------------------------------
    @property
    def quality(self) -> int:
        return self.slider.value() if hasattr(self, "slider") else 70

    def options(self) -> dict[str, Any]:
        if self.kind in ("video", "pdf"):
            return {"preset": self._choice_keys[self.choice.checkedId()]}
        if self.kind == "audio":
            return {"bitrate": self.AUDIO_BITRATES[self.bitrate.index()]}
        return {"quality": self.quality, "max_edge": self.max_edge.currentData() or None}


# ===================================================================== resize
class ResizeRotateDialog(ToolDialog):
    MODES = ["percent", "long_edge", "fit"]
    ROTATIONS = [0, 90, 180, 270]

    def __init__(self, file_paths: list[str] | None = None):
        files = file_paths or []
        super().__init__("Resize & Rotate", "RESIZE", files, primary_text="Resize")
        self.orig: tuple[int, int] | None = None
        if files:
            try:
                from tangerine.core.image_worker import ImageWorker

                self.orig = ImageWorker.size(Path(files[0]))
                w, h = self.orig
                extra = f" · first of {len(files)}" if len(files) > 1 else ""
                self.summary_label.setText(f"{self.summary_label.text()} · {w} × {h} px{extra}")
            except Exception:
                pass

        self.mode = Segmented(["Percent", "Long edge", "Fit inside"], 0)
        self.body.addWidget(self.mode)
        self.pages = QStackedWidget()
        self.body.addWidget(self.pages)

        # percent
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 4, 0, 0)
        row = QHBoxLayout()
        self.pct_slider = QSlider(Qt.Orientation.Horizontal)
        self.pct_slider.setRange(5, 300)
        self.pct_slider.setValue(50)
        self.scale_spin = QSpinBox()
        self.scale_spin.setRange(5, 400)
        self.scale_spin.setValue(50)
        self.scale_spin.setSuffix(" %")
        self.scale_spin.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.scale_spin.setFixedWidth(80)
        self.pct_slider.valueChanged.connect(self.scale_spin.setValue)
        self.scale_spin.valueChanged.connect(lambda v: self.pct_slider.setValue(min(v, 300)))
        row.addWidget(self.pct_slider, 1)
        row.addWidget(self.scale_spin)
        lay.addLayout(row)
        lay.addLayout(self._chips([25, 50, 75, 150, 200], "%", self.scale_spin))
        self.pages.addWidget(page)

        # long edge
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 4, 0, 0)
        row = QHBoxLayout()
        row.addWidget(QLabel("Longest side"))
        self.edge_spin = QSpinBox()
        self.edge_spin.setRange(16, 20000)
        self.edge_spin.setValue(1920)
        self.edge_spin.setSuffix(" px")
        self.edge_spin.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        row.addStretch()
        row.addWidget(self.edge_spin)
        lay.addLayout(row)
        lay.addLayout(self._chips([3840, 2560, 1920, 1280, 800, 512], "", self.edge_spin))
        self.pages.addWidget(page)

        # fit box
        page = QWidget()
        lay = QHBoxLayout(page)
        lay.setContentsMargins(0, 4, 0, 0)
        self.fit_w = QSpinBox()
        self.fit_h = QSpinBox()
        for spin, val in ((self.fit_w, 1920), (self.fit_h, 1080)):
            spin.setRange(0, 20000)
            spin.setValue(val)
            spin.setSuffix(" px")
            spin.setSpecialValueText("any")
            spin.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        lay.addWidget(QLabel("Width"))
        lay.addWidget(self.fit_w)
        lay.addWidget(QLabel("×  Height"))
        lay.addWidget(self.fit_h)
        lay.addStretch()
        self.pages.addWidget(page)

        self.body.addWidget(section_title("Rotate"))
        self.rotate = Segmented(["None", "90° ↻", "180°", "90° ↺"], 0)
        self.body.addWidget(self.rotate)

        self.preview_dims_label = QLabel("")
        self.preview_dims_label.setObjectName("ValueLabel")
        self.body.addWidget(self.preview_dims_label)
        self.hint.setText("Aspect ratio is always kept. Saved as a copy named with its new size.")

        self.mode.changed.connect(self.pages.setCurrentIndex)
        for sig in (self.mode.changed, self.rotate.changed, self.scale_spin.valueChanged,
                    self.edge_spin.valueChanged, self.fit_w.valueChanged, self.fit_h.valueChanged):
            sig.connect(lambda *_: self._update_preview_dims())
        self._update_preview_dims()

    @staticmethod
    def _chips(values: list[int], unit: str, spin: QSpinBox) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(6)
        for v in values:
            b = chip(f"{v}{unit}" if unit else f"{v}")
            b.clicked.connect(lambda _=False, v=v: spin.setValue(v))
            row.addWidget(b)
        row.addStretch()
        return row

    def options(self) -> dict[str, Any]:
        mode = self.MODES[self.mode.index()]
        value = self.scale_spin.value() if mode == "percent" else self.edge_spin.value()
        return {"resize_mode": mode, "value": value, "width": self.fit_w.value(),
                "height": self.fit_h.value(), "rotate": self.ROTATIONS[self.rotate.index()]}

    @property
    def params(self) -> tuple[int, int]:
        """Legacy (scale %, rotation) pair."""
        return self.scale_spin.value(), self.ROTATIONS[self.rotate.index()]

    def _update_preview_dims(self) -> None:
        if not self.orig:
            self.preview_dims_label.setText("")
            return
        from tangerine.core.image_worker import ImageWorker

        o = self.options()
        w, h = ImageWorker.output_size(self.orig, mode=o["resize_mode"], value=o["value"],
                                       width=o["width"], height=o["height"], rotate_deg=o["rotate"])
        self.preview_dims_label.setText(f"→  {w} × {h} px")


# ======================================================================= trim
class RangeSlider(QWidget):
    """Two-handle range selector drawn over an optional filmstrip / waveform."""
    rangeChanged = pyqtSignal(float, float)

    HANDLE_W = 10

    def __init__(self, duration: float, accent: QColor):
        super().__init__()
        self.duration = max(0.1, duration)
        self.start, self.end = 0.0, min(self.duration, 15.0) if self.duration > 15 else self.duration
        self.accent = accent
        self.preview: QPixmap | None = None
        self._drag: str | None = None
        self._grab_offset = 0.0
        self.setMinimumHeight(64)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_preview(self, pixmap: QPixmap | None) -> None:
        self.preview = pixmap
        self.update()

    def set_range(self, start: float, end: float, emit: bool = True) -> None:
        start = max(0.0, min(start, self.duration))
        end = max(0.0, min(end, self.duration))
        if end - start < 0.1:
            end = min(self.duration, start + 0.1)
            start = max(0.0, end - 0.1)
        self.start, self.end = start, end
        self.update()
        if emit:
            self.rangeChanged.emit(self.start, self.end)

    def _track(self) -> QRectF:
        return QRectF(self.HANDLE_W, 4, self.width() - 2 * self.HANDLE_W, self.height() - 8)

    def _x(self, t: float) -> float:
        tr = self._track()
        return tr.left() + tr.width() * t / self.duration

    def _t(self, x: float) -> float:
        tr = self._track()
        return (x - tr.left()) / max(1.0, tr.width()) * self.duration

    def mousePressEvent(self, e) -> None:
        x = e.position().x()
        xs, xe = self._x(self.start), self._x(self.end)
        if abs(x - xs) <= self.HANDLE_W + 2:
            self._drag = "start"
        elif abs(x - xe) <= self.HANDLE_W + 2:
            self._drag = "end"
        elif xs < x < xe:
            self._drag = "both"
            self._grab_offset = self._t(x) - self.start
        else:
            self._drag = "start" if x < xs else "end"
            self.mouseMoveEvent(e)

    def mouseMoveEvent(self, e) -> None:
        if not self._drag:
            return
        t = self._t(e.position().x())
        if self._drag == "start":
            self.set_range(min(t, self.end - 0.1), self.end)
        elif self._drag == "end":
            self.set_range(self.start, max(t, self.start + 0.1))
        else:
            length = self.end - self.start
            s = max(0.0, min(t - self._grab_offset, self.duration - length))
            self.set_range(s, s + length)

    def mouseReleaseEvent(self, _e) -> None:
        self._drag = None

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        tr = self._track()
        clip = QPainterPath()
        clip.addRoundedRect(tr, 6, 6)
        p.save()
        p.setClipPath(clip)
        p.fillRect(tr, QColor(TOKENS.BG_BASE))
        if self.preview and not self.preview.isNull():
            p.drawPixmap(tr.toRect(), self.preview)
        xs, xe = self._x(self.start), self._x(self.end)
        shade = QColor(5, 6, 10, 175)
        p.fillRect(QRectF(tr.left(), tr.top(), xs - tr.left(), tr.height()), shade)
        p.fillRect(QRectF(xe, tr.top(), tr.right() - xe, tr.height()), shade)
        p.restore()
        sel = QRectF(xs, tr.top(), xe - xs, tr.height())
        p.setPen(QPen(self.accent, 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(sel, 4, 4)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.accent)
        for x in (xs, xe):
            h = QRectF(x - self.HANDLE_W / 2, tr.top() - 2, self.HANDLE_W, tr.height() + 4)
            p.drawRoundedRect(h, 3, 3)
            p.setPen(QPen(QColor(255, 255, 255, 200), 1.5))
            p.drawLine(QPointF(x, h.center().y() - 6), QPointF(x, h.center().y() + 6))
            p.setPen(Qt.PenStyle.NoPen)


class TrimMediaDialog(ToolDialog):
    def __init__(self, file_paths: list[str] | None = None):
        files = file_paths or []
        super().__init__("Trim", "TRIM", files, primary_text="Save Clip")
        self.duration = 0.0
        self.is_video = False
        if files:
            try:
                from tangerine.core.media_worker import duration_of, has_stream

                self.duration = duration_of(Path(files[0])) or 0.0
                self.is_video = has_stream(Path(files[0]), "video")
            except Exception:
                pass
        if self.duration:
            self.summary_label.setText(f"{self.summary_label.text()} · {fmt_time(self.duration, False)} long")
        known = self.duration > 0
        self.duration = self.duration or 3600.0

        self.slider = RangeSlider(self.duration, QColor(TOKENS.ACCENT_TOOLS))
        self.slider.setVisible(known)
        self.body.addWidget(self.slider)

        times = QHBoxLayout()
        self.start_edit = QLineEdit()
        self.end_edit = QLineEdit()
        for edit in (self.start_edit, self.end_edit):
            edit.setFixedWidth(96)
            edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
            edit.setFont(ui_font(10.5))
            edit.editingFinished.connect(self._on_edits)
        self.length_label = QLabel()
        self.length_label.setObjectName("ValueLabel")
        self.length_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        col = QVBoxLayout()
        col.addWidget(section_title("Start"))
        col.addWidget(self.start_edit)
        times.addLayout(col)
        times.addStretch()
        times.addWidget(self.length_label)
        times.addStretch()
        col = QVBoxLayout()
        col.addWidget(section_title("End"))
        col.addWidget(self.end_edit)
        times.addLayout(col)
        self.body.addLayout(times)

        chips = QHBoxLayout()
        chips.setSpacing(6)
        for label, s, e in (("First 15 s", 0, 15), ("First 30 s", 0, 30), ("First 60 s", 0, 60)):
            if known and e >= self.duration:
                continue
            b = chip(label)
            b.clicked.connect(lambda _=False, s=s, e=e: self.slider.set_range(s, e))
            chips.addWidget(b)
        if known and self.duration > 30:
            b = chip("Last 30 s")
            b.clicked.connect(lambda: self.slider.set_range(self.duration - 30, self.duration))
            chips.addWidget(b)
        chips.addStretch()
        self.body.addLayout(chips)

        self.fast = QCheckBox("Fast cut — no re-encoding (may start on a nearby keyframe)")
        self.fast.setVisible(self.is_video)
        self.body.addWidget(self.fast)
        self.hint.setText("Drag the handles or type times like 1:05.5. Saved as a new file.")
        if len(files) > 1:
            self.hint.setText(f"The same range is cut from all {len(files)} files.")

        self.slider.rangeChanged.connect(self._sync_labels)
        self.slider.set_range(self.slider.start, self.slider.end)
        if known and files:
            self._load_preview(Path(files[0]))

    def _sync_labels(self, start: float, end: float) -> None:
        self.start_edit.setText(fmt_time(start))
        self.end_edit.setText(fmt_time(end))
        self.length_label.setText(f"{fmt_time(end - start)} clip")

    def _on_edits(self) -> None:
        s = parse_time(self.start_edit.text())
        e = parse_time(self.end_edit.text())
        self.slider.set_range(self.slider.start if s is None else s, self.slider.end if e is None else e)

    def _load_preview(self, src: Path) -> None:
        sig = _Signal(self)
        sig.ready.connect(lambda path: self.slider.set_preview(QPixmap(str(path)) if path else None))
        self._preview_signal = sig
        tmpdir = tempfile.mkdtemp(prefix="tangerine-trim-")
        is_video, duration = self.is_video, self.duration

        def work():
            from tangerine.core.media_worker import MediaWorker

            out = Path(tmpdir) / "preview.png"
            res = (MediaWorker.filmstrip(src, out, duration) if is_video
                   else MediaWorker.waveform(src, out, color="0x0EA5E9"))
            sig.ready.emit(str(res) if res else None)
        threading.Thread(target=work, daemon=True).start()

    def set_preset(self, start: float, duration: float) -> None:
        self.slider.set_range(start, start + duration)

    def options(self) -> dict[str, Any]:
        return {"start": self.slider.start, "end": self.slider.end, "precise": not self.fast.isChecked()}

    @property
    def timestamps(self) -> tuple[str, str]:
        """Legacy (HH:MM:SS start, HH:MM:SS duration)."""
        def hms(sec: float) -> str:
            sec = int(round(sec))
            return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"
        return hms(self.slider.start), hms(self.slider.end - self.slider.start)


ResizeDialog = ResizeRotateDialog
TrimDialog = TrimMediaDialog

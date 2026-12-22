"""Resolution-independent line icons drawn with QPainter on a 24×24 grid."""
from __future__ import annotations

from pathlib import Path
from typing import Callable

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QBrush, QColor, QIcon, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient,
)

P = QPointF


def _line(p: QPainter, *pts: float) -> None:
    for i in range(0, len(pts) - 2, 2):
        p.drawLine(P(pts[i], pts[i + 1]), P(pts[i + 2], pts[i + 3]))


def _poly(p: QPainter, *pts: float, close: bool = False) -> None:
    path = QPainterPath(P(pts[0], pts[1]))
    for i in range(2, len(pts), 2):
        path.lineTo(pts[i], pts[i + 1])
    if close:
        path.closeSubpath()
    p.drawPath(path)


def _doc_outline(p: QPainter) -> None:
    _poly(p, 14, 2, 6, 2, 4, 4, 4, 20, 6, 22, 18, 22, 20, 20, 20, 8, close=True)
    _poly(p, 14, 2, 14, 8, 20, 8)


# --------------------------------------------------------------------- glyphs
def _image(p, c):
    p.drawRoundedRect(QRectF(3, 3, 18, 18), 3, 3)
    p.drawEllipse(P(8.5, 8.5), 1.6, 1.6)
    _poly(p, 21, 15, 16, 10, 5, 21)


def _video(p, c):
    p.drawRoundedRect(QRectF(2, 5, 14, 14), 2.5, 2.5)
    _poly(p, 16, 10, 22, 6.5, 22, 17.5, 16, 14)


def _gif(p, c):
    p.drawRoundedRect(QRectF(2, 4, 20, 16), 2.5, 2.5)
    _line(p, 7, 4, 7, 20)
    _line(p, 17, 4, 17, 20)
    _line(p, 2, 9, 7, 9)
    _line(p, 2, 15, 7, 15)
    _line(p, 17, 9, 22, 9)
    _line(p, 17, 15, 22, 15)


def _audio(p, c):
    _poly(p, 9, 18, 9, 5, 21, 3, 21, 16)
    p.drawEllipse(P(6, 18), 3, 3)
    p.drawEllipse(P(18, 16), 3, 3)


def _document(p, c):
    _doc_outline(p)
    _line(p, 8, 13, 16, 13)
    _line(p, 8, 17, 13, 17)


def _pdf(p, c):
    _doc_outline(p)
    p.save()
    f = p.font()
    f.setPixelSize(6)
    f.setBold(True)
    p.setFont(f)
    p.drawText(QRectF(4, 11, 16, 9), Qt.AlignmentFlag.AlignCenter, "PDF")
    p.restore()


def _code(p, c):
    _poly(p, 8, 7, 3, 12, 8, 17)
    _poly(p, 16, 7, 21, 12, 16, 17)
    _line(p, 13.5, 5, 10.5, 19)


def _markdown(p, c):
    p.drawRoundedRect(QRectF(2, 5, 20, 14), 2.5, 2.5)
    _poly(p, 5, 15, 5, 9, 8, 12, 11, 9, 11, 15)
    _line(p, 16.5, 9, 16.5, 15)
    _poly(p, 14, 12.5, 16.5, 15, 19, 12.5)


def _book(p, c):
    _poly(p, 4, 19.5, 4, 4.5, 6.5, 2, 20, 2, 20, 17, 6.5, 17, 4, 19.5, 6.5, 22, 20, 22, 20, 17)


def _table(p, c):
    p.drawRoundedRect(QRectF(3, 3, 18, 18), 2.5, 2.5)
    _line(p, 3, 9, 21, 9)
    _line(p, 3, 15, 21, 15)
    _line(p, 10, 3, 10, 21)


def _json(p, c):
    path = QPainterPath(P(8, 3))
    path.cubicTo(5, 3, 6, 9, 3, 12)
    path.cubicTo(6, 15, 5, 21, 8, 21)
    p.drawPath(path)
    path = QPainterPath(P(16, 3))
    path.cubicTo(19, 3, 18, 9, 21, 12)
    path.cubicTo(18, 15, 19, 21, 16, 21)
    p.drawPath(path)
    p.drawPoint(P(12, 12))


def _slides(p, c):
    p.drawRoundedRect(QRectF(2, 3, 20, 13), 2, 2)
    _line(p, 12, 16, 12, 21)
    _line(p, 8, 21, 16, 21)
    _poly(p, 6, 12, 10, 8, 13, 11, 18, 6.5)


def _subtitle(p, c):
    p.drawRoundedRect(QRectF(2, 5, 20, 14), 2.5, 2.5)
    _line(p, 6, 13, 11, 13)
    _line(p, 14, 13, 18, 13)
    _line(p, 6, 16, 9, 16)
    _line(p, 12, 16, 18, 16)


def _archive(p, c):
    p.drawRoundedRect(QRectF(3, 7, 18, 14), 2, 2)
    _poly(p, 3, 7, 5, 3, 19, 3, 21, 7)
    _line(p, 10, 11, 14, 11)


def _folder(p, c):
    _poly(p, 2, 19, 2, 6, 4, 4, 9, 4, 11, 7, 20, 7, 22, 9, 22, 19, 2, 19, close=True)


def _file(p, c):
    _doc_outline(p)


def _compress(p, c):
    _poly(p, 4, 14, 10, 14, 10, 20)
    _line(p, 3, 21, 10, 14)
    _poly(p, 20, 10, 14, 10, 14, 4)
    _line(p, 21, 3, 14, 10)


def _merge(p, c):
    _poly(p, 12, 2, 2, 7, 12, 12, 22, 7, close=True)
    _poly(p, 2, 12, 12, 17, 22, 12)
    _poly(p, 2, 17, 12, 22, 22, 17)


def _scissors(p, c):
    p.drawEllipse(P(6, 6), 3, 3)
    p.drawEllipse(P(6, 18), 3, 3)
    _line(p, 20, 4, 8.1, 15.9)
    _line(p, 14.5, 14.5, 20, 20)
    _line(p, 8.1, 8.1, 12, 12)


def _resize(p, c):
    _poly(p, 15, 3, 21, 3, 21, 9)
    _poly(p, 9, 21, 3, 21, 3, 15)
    _line(p, 21, 3, 14, 10)
    _line(p, 3, 21, 10, 14)


def _extract(p, c):
    _line(p, 12, 3, 12, 15)
    _poly(p, 7, 10, 12, 15, 17, 10)
    _poly(p, 4, 15, 4, 20, 20, 20, 20, 15)


def _shield(p, c):
    path = QPainterPath(P(12, 2))
    path.lineTo(4, 5)
    path.lineTo(4, 11)
    path.quadTo(4, 18, 12, 22)
    path.quadTo(20, 18, 20, 11)
    path.lineTo(20, 5)
    path.closeSubpath()
    p.drawPath(path)
    _poly(p, 9, 12, 11, 14, 15, 10)


def _ocr(p, c):
    _poly(p, 3, 8, 3, 3, 8, 3)
    _poly(p, 16, 3, 21, 3, 21, 8)
    _poly(p, 21, 16, 21, 21, 16, 21)
    _poly(p, 8, 21, 3, 21, 3, 16)
    _line(p, 7.5, 9, 16.5, 9)
    _line(p, 12, 9, 12, 16)


def _mute(p, c):
    _poly(p, 3, 9, 7, 9, 12, 5, 12, 19, 7, 15, 3, 15, close=True)
    _line(p, 16, 9, 22, 15)
    _line(p, 22, 9, 16, 15)


def _normalize(p, c):
    for x, h in ((4, 4), (8, 10), (12, 16), (16, 10), (20, 4)):
        _line(p, x, 12 - h / 2, x, 12 + h / 2)


def _rotate(p, c):
    path = QPainterPath(P(20, 12))
    path.arcTo(QRectF(4, 4, 16, 16), 0, 270)
    p.drawPath(path)
    _poly(p, 16, 2.5, 12, 4, 15.5, 7)


def _float(p, c):
    p.drawRoundedRect(QRectF(2, 4, 20, 16), 2.5, 2.5)
    p.save()
    p.setBrush(c)
    p.drawRoundedRect(QRectF(11, 11, 8, 6), 1.5, 1.5)
    p.restore()


def _copy_path(p, c):
    path = QPainterPath(P(10, 13.5))
    path.lineTo(14, 9.5)
    p.drawPath(path)
    p.drawRoundedRect(QRectF(12.5, 3, 8.5, 8.5), 4.25, 4.25)
    p.drawRoundedRect(QRectF(3, 12.5, 8.5, 8.5), 4.25, 4.25)


def _terminal(p, c):
    p.drawRoundedRect(QRectF(2, 4, 20, 16), 2, 2)
    _poly(p, 6, 9, 10, 12, 6, 15)
    _line(p, 12, 15, 17, 15)


def _hash(p, c):
    _line(p, 4, 9, 20, 9)
    _line(p, 4, 15, 20, 15)
    _line(p, 10, 3, 8, 21)
    _line(p, 16, 3, 14, 21)


def _copy(p, c):
    p.drawRoundedRect(QRectF(8, 8, 13, 13), 2, 2)
    _poly(p, 4, 16, 3, 16, 3, 4, 4, 3, 15, 3, 16, 4, 16, 5)


def _move(p, c):
    _folder(p, c)
    _line(p, 8, 13, 16, 13)
    _poly(p, 13, 10, 16, 13, 13, 16)


def _zip(p, c):
    _archive(p, c)
    _line(p, 12, 3, 12, 7)


def _check(p, c):
    p.drawEllipse(P(12, 12), 9.5, 9.5)
    _poly(p, 7.5, 12.5, 10.5, 15.5, 16.5, 9)


def _alert(p, c):
    _poly(p, 12, 3, 22, 20, 2, 20, close=True)
    _line(p, 12, 9.5, 12, 14)
    p.drawPoint(P(12, 17))


def _error(p, c):
    p.drawEllipse(P(12, 12), 9.5, 9.5)
    _line(p, 8.5, 8.5, 15.5, 15.5)
    _line(p, 15.5, 8.5, 8.5, 15.5)


def _info(p, c):
    p.drawEllipse(P(12, 12), 9.5, 9.5)
    _line(p, 12, 11, 12, 16.5)
    p.drawPoint(P(12, 7.5))


def _close(p, c):
    _line(p, 6, 6, 18, 18)
    _line(p, 18, 6, 6, 18)


def _open_external(p, c):
    _poly(p, 14, 3, 21, 3, 21, 10)
    _line(p, 21, 3, 11, 13)
    _poly(p, 18, 14, 18, 21, 3, 21, 3, 6, 10, 6)


def _gear(p, c):
    p.drawEllipse(P(12, 12), 3, 3)
    import math
    for i in range(8):
        a = math.radians(i * 45)
        _line(p, 12 + 6.5 * math.cos(a), 12 + 6.5 * math.sin(a), 12 + 9.5 * math.cos(a), 12 + 9.5 * math.sin(a))
    p.drawEllipse(P(12, 12), 6.5, 6.5)


def _pause(p, c):
    p.drawRoundedRect(QRectF(6, 4, 4, 16), 1, 1)
    p.drawRoundedRect(QRectF(14, 4, 4, 16), 1, 1)


def _play(p, c):
    _poly(p, 7, 4, 19, 12, 7, 20, close=True)


def _help(p, c):
    p.drawEllipse(P(12, 12), 9.5, 9.5)
    path = QPainterPath(P(9.2, 9.2))
    path.cubicTo(9.5, 6.5, 14.8, 6.5, 14.8, 9.5)
    path.cubicTo(14.8, 11.5, 12, 11.8, 12, 14)
    p.drawPath(path)
    p.drawPoint(P(12, 17))


def _trash(p, c):
    _line(p, 3, 6, 21, 6)
    _poly(p, 9, 6, 9, 3, 15, 3, 15, 6)
    _poly(p, 5, 6, 6, 21, 18, 21, 19, 6)


def _clock(p, c):
    p.drawEllipse(P(12, 12), 9.5, 9.5)
    _poly(p, 12, 7, 12, 12, 15.5, 14)


def _keyboard(p, c):
    p.drawRoundedRect(QRectF(2, 6, 20, 12), 2, 2)
    for x in (6, 10, 14, 18):
        p.drawPoint(P(x, 10))
    _line(p, 7, 14, 17, 14)


def _chevron_down(p, c):
    _poly(p, 6, 9, 12, 15, 18, 9)


def _tick(p, c):
    _poly(p, 5, 12.5, 10, 17.5, 19, 7)


def _tangerine(p, c):
    p.drawEllipse(P(12, 13.5), 8, 8)
    path = QPainterPath(P(12, 5.5))
    path.quadTo(13, 2.5, 17, 2.5)
    path.quadTo(16, 6, 12, 5.5)
    p.drawPath(path)


GLYPHS: dict[str, Callable[[QPainter, QColor], None]] = {}
for names, fn in (
    (("PNG", "JPG", "JPEG", "WEBP", "AVIF", "TIFF", "BMP", "HEIC", "SVG", "IMAGE", "IMAGES"), _image),
    (("MP4", "WEBM", "MOV", "MKV", "AVI", "M4V", "VIDEO"), _video),
    (("GIF",), _gif),
    (("MP3", "WAV", "FLAC", "OGG", "M4A", "OPUS", "AIFF", "AUDIO"), _audio),
    (("PDF",), _pdf),
    (("DOCX", "ODT", "RTF", "DOC", "TXT", "DOCUMENT"), _document),
    (("HTML",), _code),
    (("MD",), _markdown),
    (("EPUB", "EBOOK"), _book),
    (("XLSX", "ODS", "CSV", "TSV", "SPREADSHEET"), _table),
    (("JSON",), _json),
    (("PPTX", "ODP", "PRESENTATION"), _slides),
    (("SRT", "VTT", "SUBTITLE"), _subtitle),
    (("TAR.GZ", "ARCHIVE", "EXTRACT ARCHIVE"), _archive),
    (("ZIP", "SHARE"), _zip),
    (("FOLDER",), _folder),
    (("FILE", "OTHER", "MIXED"), _file),
    (("COMPRESS",), _compress),
    (("MERGE",), _merge),
    (("SPLIT", "TRIM"), _scissors),
    (("RESIZE",), _resize),
    (("EXTRACT",), _extract),
    (("CLEAN EXIF",), _shield),
    (("OCR",), _ocr),
    (("MUTE",), _mute),
    (("NORMALIZE",), _normalize),
    (("ROTATE",), _rotate),
    (("FLOAT", "SHELF"), _float),
    (("COPY PATH",), _copy_path),
    (("TERMINAL",), _terminal),
    (("SHA256",), _hash),
    (("COPY",), _copy),
    (("MOVE",), _move),
    (("CHECK", "SUCCESS"), _check),
    (("ALERT", "WARNING"), _alert),
    (("ERROR",), _error),
    (("INFO",), _info),
    (("CLOSE",), _close),
    (("OPEN",), _open_external),
    (("GEAR", "SETTINGS"), _gear),
    (("PAUSE",), _pause),
    (("PLAY",), _play),
    (("HELP",), _help),
    (("TRASH",), _trash),
    (("CLOCK", "RECENT"), _clock),
    (("KEYBOARD",), _keyboard),
    (("CHEVRON DOWN",), _chevron_down),
    (("TICK",), _tick),
    (("TANGERINE",), _tangerine),
):
    for n in names:
        GLYPHS[n] = fn

KIND_ICONS = {
    "image": "IMAGE", "vector": "SVG", "video": "VIDEO", "audio": "AUDIO", "pdf": "PDF",
    "document": "DOCUMENT", "text": "MD", "ebook": "EPUB", "spreadsheet": "SPREADSHEET",
    "presentation": "PRESENTATION", "subtitle": "SUBTITLE", "data": "JSON", "archive": "ARCHIVE",
    "folder": "FOLDER", "other": "FILE", "mixed": "FILE",
}


class VectorIconEngine:
    """Draws crisp 24×24 normalised vector icons (no emoji, no image files)."""

    @staticmethod
    def has(name: str) -> bool:
        return name.upper() in GLYPHS

    @staticmethod
    def draw(painter: QPainter, name: str, center: QPointF, size: float = 20.0,
             color: QColor = QColor(255, 255, 255), stroke: float = 2.0) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        scale = size / 24.0
        painter.translate(center.x() - size / 2.0, center.y() - size / 2.0)
        painter.scale(scale, scale)
        painter.setPen(QPen(color, stroke, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                            Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        GLYPHS.get(name.upper(), _tangerine)(painter, color)
        painter.restore()

    @classmethod
    def pixmap(cls, name: str, size: int = 32, color: QColor = QColor(255, 126, 20),
               device_ratio: float = 2.0) -> QPixmap:
        px = QPixmap(round(size * device_ratio), round(size * device_ratio))
        px.setDevicePixelRatio(device_ratio)
        px.fill(Qt.GlobalColor.transparent)
        p = QPainter(px)
        cls.draw(p, name, QPointF(size / 2, size / 2), size * 0.8, color)
        p.end()
        return px

    @classmethod
    def as_qicon(cls, name: str, size: int = 32, color: QColor = QColor(255, 126, 20)) -> QIcon:
        if name.upper() == "TANGERINE" and color == QColor(255, 126, 20):
            return app_icon()
        return QIcon(cls.pixmap(name, size, color))


# ------------------------------------------------------------------ app icon
def paint_app_icon(p: QPainter, rect: QRectF, muted: bool = False) -> None:
    """Fallback drawing, used only if the PNG resources are missing."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = min(rect.width(), rect.height())
    cx, cy = rect.center().x(), rect.center().y() + s * 0.05
    r = s * 0.40
    body = QRadialGradient(P(cx - r * 0.35, cy - r * 0.4), r * 1.5)
    if muted:
        body.setColorAt(0.0, QColor(190, 190, 196))
        body.setColorAt(1.0, QColor(110, 112, 122))
    else:
        body.setColorAt(0.0, QColor(255, 176, 82))
        body.setColorAt(0.55, QColor(255, 126, 20))
        body.setColorAt(1.0, QColor(214, 84, 6))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(body))
    p.drawEllipse(P(cx, cy), r, r)
    # soft highlight
    hl = QRadialGradient(P(cx - r * 0.38, cy - r * 0.42), r * 0.5)
    hl.setColorAt(0.0, QColor(255, 255, 255, 120))
    hl.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.setBrush(QBrush(hl))
    p.drawEllipse(P(cx - r * 0.38, cy - r * 0.42), r * 0.5, r * 0.5)
    # leaf
    leaf = QPainterPath(P(cx + r * 0.05, cy - r * 0.92))
    leaf.cubicTo(cx + r * 0.15, cy - r * 1.35, cx + r * 0.75, cy - r * 1.45, cx + r * 0.95, cy - r * 1.25)
    leaf.cubicTo(cx + r * 0.7, cy - r * 0.9, cx + r * 0.3, cy - r * 0.85, cx + r * 0.05, cy - r * 0.92)
    g = QLinearGradient(P(cx, cy - r * 1.4), P(cx + r, cy - r * 0.9))
    g.setColorAt(0.0, QColor(120, 120, 128) if muted else QColor(74, 222, 128))
    g.setColorAt(1.0, QColor(90, 90, 98) if muted else QColor(22, 163, 74))
    p.setBrush(QBrush(g))
    p.drawPath(leaf)
    # stem dimple
    p.setBrush(QColor(80, 60, 30, 160) if not muted else QColor(60, 60, 60, 160))
    p.drawEllipse(P(cx + r * 0.02, cy - r * 0.9), s * 0.025, s * 0.025)
    p.restore()


RESOURCES = Path(__file__).resolve().parent.parent / "resources"
ICON_SIZES = (16, 22, 24, 32, 48, 64, 128, 256)


def _greyed(img: QImage) -> QImage:
    """Desaturated, slightly faded copy (the tray icon while gestures are paused)."""
    grey = img.convertToFormat(QImage.Format.Format_ARGB32)
    for y in range(grey.height()):
        for x in range(grey.width()):
            c = grey.pixelColor(x, y)
            if c.alpha():
                v = int(0.3 * c.red() + 0.59 * c.green() + 0.11 * c.blue())
                grey.setPixelColor(x, y, QColor(v, v, v, int(c.alpha() * 0.75)))
    return grey


def _resource_pixmap(name: str, size: int, muted: bool) -> QPixmap | None:
    img = QImage(str(RESOURCES / name))
    if img.isNull():
        return None
    img = img.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    return QPixmap.fromImage(_greyed(img) if muted else img)


def _painted(size: int, muted: bool) -> QPixmap:
    px = QPixmap(size, size)
    px.fill(Qt.GlobalColor.transparent)
    p = QPainter(px)
    paint_app_icon(p, QRectF(0, 0, size, size), muted)
    p.end()
    return px


def app_icon_pixmap(size: int = 256, muted: bool = False) -> QPixmap:
    """The full app icon (rounded square) for windows, dialogs and the app menu."""
    return _resource_pixmap("app-icon.png", size, muted) or _painted(size, muted)


def tray_icon_pixmap(size: int = 22, muted: bool = False) -> QPixmap:
    """Just the wheel, which reads better than a dark square on a top bar."""
    return _resource_pixmap("tray-icon.png", size, muted) or _painted(size, muted)


def _multi_size(fn, muted: bool) -> QIcon:
    icon = QIcon()
    for s in ICON_SIZES:
        icon.addPixmap(fn(s, muted))
    return icon


def app_icon(muted: bool = False) -> QIcon:
    return _multi_size(app_icon_pixmap, muted)


def tray_icon(muted: bool = False) -> QIcon:
    return _multi_size(tray_icon_pixmap, muted)

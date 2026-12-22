"""Floating shelf: an always-on-top tray for files. Drop files in, drag them out
into any app, Space to preview (Quick Look), Delete to remove."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QMimeData, QPoint, QRectF, QSize, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import (
    QFont,
    QColor, QCursor, QDrag, QGuiApplication, QIcon, QImageReader, QKeyEvent, QPainter,
    QPainterPath, QPen, QPixmap,
)
from PyQt6.QtWidgets import (
    QAbstractItemView, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QMenu, QPlainTextEdit, QPushButton, QSizeGrip, QVBoxLayout, QWidget,
)

from tangerine.ui import desktop
from tangerine.ui.icons import VectorIconEngine
from tangerine.ui.theme import TOKENS, get_app_stylesheet, ui_font

ACCENT = QColor(TOKENS.ACCENT_ACTIONS)
TEXT_PREVIEW_EXTS = {".txt", ".md", ".csv", ".tsv", ".json", ".srt", ".vtt", ".py", ".log",
                     ".html", ".xml", ".yaml", ".yml", ".ini", ".toml", ".sh"}


def _human(n: int) -> str:
    from tangerine.core.dispatcher import human_size

    return human_size(n)


def _folder_summary(path: Path) -> str:
    try:
        n = sum(1 for _ in path.iterdir())
    except OSError:
        return "Folder"
    return f"Folder · {n} item{'s' if n != 1 else ''}"


def thumbnail(path: Path, size: int = 44) -> QIcon:
    reader = QImageReader(str(path))
    if reader.canRead():
        src = reader.size()
        if src.isValid() and src.width() > 0 and src.height() > 0:
            src.scale(size * 2, size * 2, Qt.AspectRatioMode.KeepAspectRatio)
            reader.setScaledSize(src)
        reader.setAutoTransform(True)
        img = reader.read()
        if not img.isNull():
            if path.suffix.lower() == ".pdf":  # Qt renders PDF pages on transparent: put them on paper
                page = QPixmap(img.size())
                page.fill(QColor("white"))
                p = QPainter(page)
                p.drawImage(0, 0, img)
                p.end()
                return QIcon(page)
            return QIcon(QPixmap.fromImage(img))
    return kind_tile(path, size)


def kind_tile(path: Path, size: int = 44) -> QIcon:
    """App-styled tile with the file-kind glyph (theme icons are often dark-on-dark here)."""
    from tangerine.core.catalog import file_kind
    from tangerine.ui.icons import KIND_ICONS

    ratio = 2
    px = QPixmap(size * ratio, size * ratio)
    px.setDevicePixelRatio(ratio)
    px.fill(Qt.GlobalColor.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(255, 255, 255, 30), 1))
    p.setBrush(QColor(TOKENS.BG_HOVER))
    p.drawRoundedRect(QRectF(1, 1, size - 2, size - 2), 9, 9)
    kind = file_kind(path)
    color = QColor(TOKENS.ACCENT_TOOLS) if kind == "folder" else QColor(TOKENS.TEXT_PRIMARY)
    VectorIconEngine.draw(p, KIND_ICONS.get(kind, "FILE"), QRectF(0, 0, size, size).center(), size * 0.5, color)
    p.end()
    return QIcon(px)


def _urls_mime(paths: list[Path]) -> QMimeData:
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
    # GNOME apps also understand this for copy semantics
    mime.setData("x-special/gnome-copied-files",
                 ("copy\n" + "\n".join(QUrl.fromLocalFile(str(p)).toString() for p in paths)).encode())
    return mime


class QuickLook(QWidget):
    """Space-bar preview for images and text; other files open in their app."""

    def __init__(self, path: Path):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint)
        self.setWindowTitle(path.name)
        self.setStyleSheet(get_app_stylesheet(ACCENT.name()) + f"QWidget#Surface{{background:{TOKENS.BG_BASE};}}")
        self.setObjectName("Surface")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else None
        max_w, max_h = (int(geo.width() * 0.7), int(geo.height() * 0.75)) if geo else (1000, 700)
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        if reader.canRead():
            img = reader.read()
            pix = QPixmap.fromImage(img).scaled(max_w, max_h, Qt.AspectRatioMode.KeepAspectRatio,
                                                Qt.TransformationMode.SmoothTransformation)
            label = QLabel()
            label.setPixmap(pix)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lay.addWidget(label)
        else:
            text = QPlainTextEdit()
            text.setReadOnly(True)
            text.setFont(ui_font(10))
            try:
                with open(path, "r", encoding="utf-8", errors="replace") as f:
                    text.setPlainText(f.read(200_000))
            except OSError as e:
                text.setPlainText(str(e))
            text.setMinimumSize(min(760, max_w), min(520, max_h))
            lay.addWidget(text)
        caption = QLabel(f"{path.name}  ·  {_human(path.stat().st_size)}  ·  Space or Esc to close")
        caption.setObjectName("MutedLabel")
        caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(caption)
        self.adjustSize()
        if geo:
            self.move(geo.center() - self.rect().center())

    @staticmethod
    def can_preview(path: Path) -> bool:
        return QImageReader(str(path)).canRead() or path.suffix.lower() in TEXT_PREVIEW_EXTS

    def keyPressEvent(self, e: QKeyEvent) -> None:
        if e.key() in (Qt.Key.Key_Space, Qt.Key.Key_Escape):
            self.close()
        else:
            super().keyPressEvent(e)


class ShelfList(QListWidget):
    files_dropped = pyqtSignal(list)

    def __init__(self):
        super().__init__()
        self.setIconSize(QSize(40, 40))
        self.setSpacing(2)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.CopyAction)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTextElideMode(Qt.TextElideMode.ElideMiddle)

    def paths(self, only_selected: bool = False) -> list[Path]:
        items = self.selectedItems() if only_selected else [self.item(i) for i in range(self.count())]
        return [Path(it.data(Qt.ItemDataRole.UserRole)) for it in items if it is not None]

    def mimeTypes(self) -> list[str]:
        return ["text/uri-list"]

    def mimeData(self, items) -> QMimeData:
        return _urls_mime([Path(i.data(Qt.ItemDataRole.UserRole)) for i in items])

    def supportedDropActions(self) -> Qt.DropAction:
        return Qt.DropAction.CopyAction

    def startDrag(self, actions) -> None:
        items = self.selectedItems()
        if not items:
            return
        drag = QDrag(self)
        drag.setMimeData(self.mimeData(items))
        drag.setPixmap(items[0].icon().pixmap(48, 48))
        drag.exec(Qt.DropAction.CopyAction)

    def dragEnterEvent(self, e) -> None:
        if e.mimeData().hasUrls() and e.source() is not self:
            e.setDropAction(Qt.DropAction.CopyAction)
            e.accept()
        else:
            e.ignore()

    def dragMoveEvent(self, e) -> None:
        if e.mimeData().hasUrls() and e.source() is not self:
            e.setDropAction(Qt.DropAction.CopyAction)
            e.accept()
        else:
            e.ignore()

    def dropEvent(self, e) -> None:
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        e.setDropAction(Qt.DropAction.CopyAction)  # never let the source delete its files
        e.accept()
        if paths:
            self.files_dropped.emit(paths)


class FloatingShelf(QWidget):
    _instance: "FloatingShelf | None" = None

    def __init__(self):
        super().__init__(None)
        self.setWindowTitle("Tangerine Shelf")
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet(get_app_stylesheet(ACCENT.name()))
        self.setAcceptDrops(True)
        self.resize(300, 340)
        self.setMinimumSize(240, 200)
        self._drag_from: QPoint | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 10, 8)
        root.setSpacing(6)

        self.header = QWidget()
        self.header.setCursor(Qt.CursorShape.SizeAllCursor)
        head = QHBoxLayout(self.header)
        head.setContentsMargins(4, 0, 0, 0)
        head.setSpacing(4)
        icon = QLabel()
        icon.setPixmap(VectorIconEngine.pixmap("FLOAT", 18, ACCENT))
        self.title = QLabel("Shelf")
        self.title.setFont(ui_font(10.5, QFont.Weight.DemiBold))
        head.addWidget(icon)
        head.addWidget(self.title)
        head.addStretch()

        self.drag_all = QPushButton("Drag all")
        self.drag_all.setObjectName("Chip")
        self.drag_all.setToolTip("Press and drag to drop every item into another app")
        self.drag_all.setCursor(Qt.CursorShape.OpenHandCursor)
        self.drag_all.pressed.connect(self._drag_everything)
        head.addWidget(self.drag_all)
        for name, tip, slot in (("TRASH", "Clear the shelf", self.clear), ("CLOSE", "Close", self.close)):
            b = QPushButton()
            b.setObjectName("GhostButton")
            b.setIcon(VectorIconEngine.as_qicon(name, 14, QColor(TOKENS.TEXT_SECONDARY)))
            b.setFixedSize(26, 26)
            b.setToolTip(tip)
            b.clicked.connect(slot)
            head.addWidget(b)
        root.addWidget(self.header)

        self.list = ShelfList()
        self.list.files_dropped.connect(self.add_files)
        self.list.itemDoubleClicked.connect(lambda it: desktop.open_path(it.data(Qt.ItemDataRole.UserRole)))
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._context_menu)
        root.addWidget(self.list, 1)

        self.empty = QLabel("Drop files here to keep them handy,\nthen drag them out into any app.")
        self.empty.setObjectName("MutedLabel")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.empty, 1)

        foot = QHBoxLayout()
        hint = QLabel("Space preview · Del remove · double-click open")
        hint.setObjectName("HintLabel")
        foot.addWidget(hint, 1)
        foot.addWidget(QSizeGrip(self), 0, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignRight)
        root.addLayout(foot)
        self._refresh()

    # ---- singleton --------------------------------------------------------
    @classmethod
    def instance(cls) -> "FloatingShelf":
        if cls._instance is None:
            cls._instance = FloatingShelf()
        return cls._instance

    @classmethod
    def float_files(cls, paths: list[str]) -> "FloatingShelf":
        shelf = cls.instance()
        first_show = not shelf.isVisible()
        shelf.add_files(paths)
        if first_show:
            pos = QCursor.pos()
            screen = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
            x, y = pos.x() + 24, pos.y() - shelf.height() // 2
            if screen is not None:
                g = screen.availableGeometry()
                x = min(max(g.left() + 8, x), g.right() - shelf.width() - 8)
                y = min(max(g.top() + 8, y), g.bottom() - shelf.height() - 8)
            shelf.move(x, y)
        shelf.show()
        shelf.raise_()
        return shelf

    # ---- content ------------------------------------------------------------
    def add_files(self, paths: list[str]) -> None:
        existing = {str(p) for p in self.list.paths()}
        for raw in paths:
            p = Path(raw)
            if not p.exists() or str(p) in existing:
                continue
            existing.add(str(p))
            size = _folder_summary(p) if p.is_dir() else _human(p.stat().st_size)
            item = QListWidgetItem(thumbnail(p), f"{p.name}\n{size}")
            item.setData(Qt.ItemDataRole.UserRole, str(p))
            item.setToolTip(str(p))
            self.list.addItem(item)
        self._refresh()

    def remove_selected(self) -> None:
        for it in self.list.selectedItems():
            self.list.takeItem(self.list.row(it))
        self._refresh()

    def clear(self) -> None:
        self.list.clear()
        self._refresh()

    def _refresh(self) -> None:
        n = self.list.count()
        self.title.setText(f"Shelf · {n}" if n else "Shelf")
        self.list.setVisible(n > 0)
        self.empty.setVisible(n == 0)
        self.drag_all.setEnabled(n > 0)

    def _drag_everything(self) -> None:
        paths = [p for p in self.list.paths() if p.exists()]
        if not paths:
            return
        drag = QDrag(self)
        drag.setMimeData(_urls_mime(paths))
        drag.setPixmap(VectorIconEngine.pixmap("FLOAT", 40, ACCENT))
        drag.exec(Qt.DropAction.CopyAction)
        self.drag_all.setDown(False)

    def _context_menu(self, pos) -> None:
        item = self.list.itemAt(pos)
        if item is None:
            return
        path = Path(item.data(Qt.ItemDataRole.UserRole))
        menu = QMenu(self)
        menu.addAction("Open", lambda: desktop.open_path(path))
        menu.addAction("Quick Look", lambda: self.quick_look(path))
        menu.addAction("Show in Folder", lambda: desktop.reveal(path))
        menu.addAction("Copy Path", lambda: QGuiApplication.clipboard().setText(str(path)))
        menu.addSeparator()
        menu.addAction("Remove from Shelf", self.remove_selected)
        menu.exec(self.list.mapToGlobal(pos))

    def quick_look(self, path: Path | None = None) -> None:
        if path is None:
            sel = self.list.paths(only_selected=True)
            if not sel:
                return
            path = sel[0]
        if not path.exists():
            return
        if path.is_file() and QuickLook.can_preview(path):
            self._ql = QuickLook(path)
            self._ql.show()
            self._ql.activateWindow()
        else:
            desktop.open_path(path)

    # ---- events -------------------------------------------------------------
    def keyPressEvent(self, e: QKeyEvent) -> None:
        if e.key() == Qt.Key.Key_Space:
            self.quick_look()
        elif e.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.remove_selected()
        elif e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            for p in self.list.paths(only_selected=True):
                desktop.open_path(p)
        elif e.key() == Qt.Key.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(e)

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton and e.position().y() < self.header.geometry().bottom() + 4:
            self._drag_from = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e) -> None:
        if self._drag_from is not None and e.buttons() & Qt.MouseButton.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag_from)

    def mouseReleaseEvent(self, _e) -> None:
        self._drag_from = None

    def dragEnterEvent(self, e) -> None:
        if e.mimeData().hasUrls() and e.source() is not self.list:
            e.setDropAction(Qt.DropAction.CopyAction)
            e.accept()

    def dropEvent(self, e) -> None:
        e.setDropAction(Qt.DropAction.CopyAction)
        e.accept()
        self.add_files([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(r, 14, 14)
        p.fillPath(path, QColor(20, 23, 34, 244))
        p.setPen(QPen(QColor(ACCENT.red(), ACCENT.green(), ACCENT.blue(), 110), 1))
        p.drawPath(path)


# Legacy name used by older code
def FloatingShelfWindow(file_paths: list[str]) -> FloatingShelf:  # noqa: N802
    return FloatingShelf.float_files(file_paths)


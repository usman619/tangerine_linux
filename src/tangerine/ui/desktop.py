"""Open files and reveal them in the user's file manager."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QDesktopServices


def open_path(path: str | Path) -> bool:
    return QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


def reveal(paths: list[str | Path] | str | Path) -> bool:
    """Show items selected in Nautilus/Dolphin/Nemo/Thunar (org.freedesktop.FileManager1),
    falling back to opening the containing folder."""
    items = [Path(p) for p in (paths if isinstance(paths, list) else [paths])]
    items = [p for p in items if p.exists()]
    if not items:
        return False
    try:
        from PyQt6.QtDBus import QDBusConnection, QDBusInterface

        iface = QDBusInterface(
            "org.freedesktop.FileManager1", "/org/freedesktop/FileManager1",
            "org.freedesktop.FileManager1", QDBusConnection.sessionBus(),
        )
        if iface.isValid():
            reply = iface.call("ShowItems", [p.resolve().as_uri() for p in items], "")
            if not reply.errorName():
                return True
    except Exception:
        pass
    return open_path(items[0].parent if items[0].is_file() else items[0])

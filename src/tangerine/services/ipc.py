"""Single-instance guard + command channel.

`tangerine-linux photo.png` or `tangerine-linux --summon convert` started while
Tangerine is already running forwards the request to the running instance and
exits. That powers the file-manager right-click entries and
desktop-environment keyboard shortcuts (the Wayland-friendly way to open a wheel).
"""
from __future__ import annotations

import json
import os

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtNetwork import QLocalServer, QLocalSocket


def server_name() -> str:
    return f"tangerine-linux-{os.getuid()}"


def send_to_running(payload: dict, timeout_ms: int = 800) -> bool:
    """True if a running instance accepted the message."""
    sock = QLocalSocket()
    sock.connectToServer(server_name())
    if not sock.waitForConnected(timeout_ms):
        return False
    sock.write(json.dumps(payload).encode("utf-8") + b"\n")
    sock.flush()
    sock.waitForBytesWritten(timeout_ms)
    sock.disconnectFromServer()
    return True


class InstanceServer(QObject):
    message = pyqtSignal(dict)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._server = QLocalServer(self)
        self._server.newConnection.connect(self._on_connection)

    def listen(self) -> bool:
        name = server_name()
        if not self._server.listen(name):
            QLocalServer.removeServer(name)  # stale socket from a crash
            return self._server.listen(name)
        return True

    def _on_connection(self) -> None:
        while self._server.hasPendingConnections():
            sock = self._server.nextPendingConnection()
            if sock is None:
                break
            buf = bytearray()

            def read(s: QLocalSocket = sock, b: bytearray = buf) -> None:
                b.extend(bytes(s.readAll()))
                while b"\n" in b:
                    line, _, rest = bytes(b).partition(b"\n")
                    b[:] = rest
                    try:
                        payload = json.loads(line.decode("utf-8"))
                    except (ValueError, UnicodeDecodeError):
                        continue
                    if isinstance(payload, dict):
                        self.message.emit(payload)

            sock.readyRead.connect(read)
            sock.disconnected.connect(sock.deleteLater)
            if sock.bytesAvailable():
                read()

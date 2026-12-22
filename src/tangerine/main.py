from __future__ import annotations

import argparse
import os
import signal
import sys

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication, QSystemTrayIcon

from tangerine.config import CONFIG

MODE_ARGS = {"convert": "CONVERT", "tools": "TOOLS", "actions": "ACTIONS"}


def parse_args(argv: list[str]) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        prog="tangerine-linux",
        description="Drag a file, tap Shift / Alt / Ctrl, drop it on the wheel. "
                    "With FILES, opens the wheel for those files.",
    )
    ap.add_argument("files", nargs="*", help="files or folders to open the wheel with (used by file-manager menus)")
    ap.add_argument("-m", "--mode", choices=list(MODE_ARGS), default="convert",
                    help="which wheel to open for FILES (default: convert)")
    ap.add_argument("--summon", nargs="?", const="convert", choices=list(MODE_ARGS),
                    help="open a wheel under the cursor (bind this to a keyboard shortcut)")
    ap.add_argument("--preferences", action="store_true", help="open Preferences")
    ap.add_argument("--quit", action="store_true", help="quit the running instance")
    ap.add_argument("--version", action="version", version=f"{CONFIG.APP_NAME} {CONFIG.VERSION}")
    return ap.parse_args(argv)


def build_payload(args: argparse.Namespace) -> dict | None:
    if args.quit:
        return {"cmd": "quit"}
    if args.preferences:
        return {"cmd": "preferences"}
    if args.files:
        files = [os.path.abspath(f) for f in args.files if os.path.exists(f)]
        return {"cmd": "open", "files": files, "mode": MODE_ARGS[args.mode]}
    if args.summon:
        return {"cmd": "summon", "mode": MODE_ARGS[args.summon]}
    return None


def main(argv: list[str] | None = None) -> int:
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    args = parse_args(sys.argv[1:] if argv is None else argv)

    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName(CONFIG.APP_NAME)
    app.setApplicationVersion(CONFIG.VERSION)
    app.setDesktopFileName("tangerine-linux")

    from tangerine.services.ipc import InstanceServer, send_to_running

    payload = build_payload(args)
    if send_to_running(payload or {"cmd": "ping"}):
        if payload is None:
            print(f"{CONFIG.APP_NAME} is already running (look for the tangerine in your tray).")
        return 0
    if args.quit:
        print(f"{CONFIG.APP_NAME} isn't running.")
        return 0

    # Imported after the single-instance check so a forwarded call starts fast.
    from tangerine.services.hotkey_listener import GlobalModifierMonitor, HotkeyBridge
    from tangerine.settings import Settings
    from tangerine.ui.icons import app_icon
    from tangerine.ui.preferences import AboutDialog, PreferencesDialog, WelcomeDialog
    from tangerine.ui.radial_overlay import RadialDropOverlay, modifier_labels_from
    from tangerine.ui.shelf import FloatingShelf
    from tangerine.ui.task_runner import TaskRunner
    from tangerine.ui.tray_icon import TangerineTray

    app.setWindowIcon(app_icon())
    server = InstanceServer(app)
    server.listen()

    settings = Settings()
    overlay = RadialDropOverlay(modifier_labels_from(settings.prefs))
    runner = TaskRunner(settings)
    overlay.activated.connect(runner.run)

    bridge = HotkeyBridge()
    monitor = GlobalModifierMonitor(bridge, settings.prefs.modifier_map())
    monitor.enabled = settings.prefs.gestures_enabled
    gestures_ok = monitor.start()
    bridge.summon_wheel.connect(lambda mode: overlay.summon(mode))
    bridge.dismiss_wheel.connect(overlay.hide)
    overlay.visibility_changed.connect(lambda visible: setattr(monitor, "overlay_open", visible))

    dialogs: dict[str, object] = {}

    def show_single(key: str, factory) -> None:
        existing = dialogs.get(key)
        if existing is not None and existing.isVisible():  # type: ignore[attr-defined]
            existing.raise_()  # type: ignore[attr-defined]
            existing.activateWindow()  # type: ignore[attr-defined]
            return
        dlg = factory()
        dialogs[key] = dlg
        dlg.exec()

    def open_preferences() -> None:
        show_single("prefs", lambda: PreferencesDialog(settings, gestures_ok, monitor.error))

    def open_help() -> None:
        show_single("help", lambda: WelcomeDialog(settings, open_preferences))

    def apply_settings() -> None:
        monitor.set_modifier_map(settings.prefs.modifier_map())
        monitor.enabled = settings.prefs.gestures_enabled
        overlay.set_modifier_labels(modifier_labels_from(settings.prefs))

    settings.changed.connect(apply_settings)

    def summon(mode: str, files: list[str] | None = None) -> None:
        overlay.summon(mode, files if files is not None else [])

    tray = TangerineTray(
        app, summon, settings, runner=runner,
        on_preferences=open_preferences, on_help=open_help,
        on_about=lambda: show_single("about", AboutDialog),
        on_shelf=lambda: FloatingShelf.instance().show(),
    )
    tray.show()

    def handle(msg: dict) -> None:
        cmd = msg.get("cmd")
        mode = str(msg.get("mode", "CONVERT")).upper()
        if cmd == "open":
            files = [f for f in msg.get("files", []) if os.path.exists(f)]
            summon(mode, files)
        elif cmd == "summon":
            summon(mode)
        elif cmd == "preferences":
            open_preferences()
        elif cmd == "quit":
            app.quit()

    server.message.connect(handle)
    if payload:
        QTimer.singleShot(200, lambda: handle(payload))

    if not settings.prefs.first_run_done:
        settings.update(first_run_done=True)
        QTimer.singleShot(700, open_help)

    if not QSystemTrayIcon.isSystemTrayAvailable():
        print("Note: no system tray detected. On GNOME, enable the AppIndicator extension; "
              "meanwhile use `tangerine-linux --preferences` / `--summon`.")
    print(f"{CONFIG.APP_NAME} {CONFIG.VERSION} is running in the tray.")
    if gestures_ok:
        keys = ", ".join(f"{k.title()} → {v.title()}" for k, v in settings.prefs.modifier_map().items())
        print(f"  Drag files and tap a key: {keys}.")
    else:
        print(f"  Drag gestures unavailable ({monitor.error}). Use the tray, the file manager menu, or --summon.")

    app.aboutToQuit.connect(monitor.stop)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

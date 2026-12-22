"""Freedesktop integration: app-menu launcher, file-manager context menus, autostart, icon.

Right-clicking files is offered through each file manager's own extension point
(Nautilus scripts, Nemo actions, Dolphin service menus). We deliberately do not
declare MimeType= in the launcher: a user-level desktop file with MimeType wins
over system apps for any type that has no explicit default, so double-clicking an
.srt, .md or .avif could start opening in Open-Tangerine instead of the viewer.
"""
from __future__ import annotations

import os
import shlex
import stat
import subprocess
import sys
from pathlib import Path

from tangerine.config import CONFIG

DESKTOP_ID = "tangerine-linux.desktop"
ICON_NAME = "tangerine-linux"
MARKER = "Installed by Open-Tangerine"

# (mode argument, menu label)
WHEELS = (("convert", "Convert"), ("tools", "Tools"), ("actions", "Actions"))


def _data_home() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def _config_home() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


def launch_command() -> str:
    """Command that starts this exact installation (works from a venv that isn't on PATH)."""
    return f"{shlex.quote(sys.executable)} -m tangerine.main"


def _desktop_quote(arg: str) -> str:
    """Quote for a .desktop Exec= line (the spec allows only double quotes)."""
    if arg and not any(c in arg for c in ' \t\n"\'\\><~|&;$*?#()`'):
        return arg
    quoted = '"' + "".join("\\" + c if c in '"`$\\' else c for c in arg) + '"'
    return quoted.replace("\\", "\\\\")  # string-level escaping applies on top of Exec quoting


def desktop_command() -> str:
    return f"{_desktop_quote(sys.executable)} -m tangerine.main"


def _entry(exec_line: str, *, autostart: bool = False, command: str | None = None) -> str:
    command = command or desktop_command()
    lines = [
        "[Desktop Entry]",
        "Type=Application",
        f"Name={CONFIG.APP_NAME}",
        "GenericName=File Converter",
        "Comment=Drag a file, tap Shift, drop — convert, compress and act on files locally",
        f"Exec={exec_line}",
        f"Icon={ICON_NAME}",
        "Terminal=false",
        "Categories=Utility;",
        "Keywords=convert;converter;compress;pdf;image;video;audio;radial;",
        "StartupNotify=false",
    ]
    if autostart:
        lines.append("X-GNOME-Autostart-enabled=true")
        return "\n".join(lines) + "\n"
    lines.append("Actions=convert;tools;actions;preferences;")
    lines.append("")
    for action, label in WHEELS:
        lines += [f"[Desktop Action {action}]", f"Name={label} Wheel", f"Exec={command} --summon {action}", ""]
    lines += ["[Desktop Action preferences]", "Name=Preferences", f"Exec={command} --preferences", ""]
    return "\n".join(lines)


def install_icon() -> Path:
    from tangerine.ui.icons import app_icon_pixmap

    hicolor = _data_home() / "icons" / "hicolor"
    for size in (16, 24, 32, 48, 64, 128, 256, 512):
        path = hicolor / f"{size}x{size}" / "apps" / f"{ICON_NAME}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        app_icon_pixmap(size).save(str(path), "PNG")
    try:  # refresh the icon cache so menus pick up a changed icon
        subprocess.run(["gtk-update-icon-cache", "-f", "-t", str(hicolor)], capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        pass
    return hicolor / "256x256" / "apps" / f"{ICON_NAME}.png"


# ----------------------------------------------------------- file managers
def _nautilus_dir() -> Path:
    return _data_home() / "nautilus" / "scripts"


def _nemo_dir() -> Path:
    return _data_home() / "nemo" / "actions"


def _dolphin_file() -> Path:
    return _data_home() / "kio" / "servicemenus" / "open-tangerine.desktop"


def _nautilus_script(mode: str) -> str:
    # Nautilus runs scripts in the viewed folder with the selection as arguments;
    # the env var holds absolute paths, which also covers search results and Recent.
    return (
        "#!/bin/sh\n"
        f"# {MARKER} (Preferences → System). Safe to delete.\n"
        'if [ -n "$NAUTILUS_SCRIPT_SELECTED_FILE_PATHS" ]; then\n'
        "  set -f\n"
        "  IFS='\n'\n"
        "  set -- $NAUTILUS_SCRIPT_SELECTED_FILE_PATHS\n"
        "fi\n"
        f'exec {launch_command()} --mode {mode} -- "$@"\n'
    )


def _nemo_action(mode: str, label: str) -> str:
    return "\n".join([
        f"# {MARKER}. Safe to delete.",
        "[Nemo Action]",
        f"Name={CONFIG.APP_NAME}: {label}…",
        f"Comment=Open the {label} wheel for the selection",
        f"Exec={desktop_command()} --mode {mode} -- %F",
        f"Icon-Name={ICON_NAME}",
        "Selection=notnone",
        "Extensions=any;",
        "",
    ])


def _dolphin_menu() -> str:
    lines = [
        f"# {MARKER}. Safe to delete.",
        "[Desktop Entry]",
        "Type=Service",
        "MimeType=all/all;",
        "X-KDE-Submenu=" + CONFIG.APP_NAME,
        "Actions=" + ";".join(m for m, _ in WHEELS) + ";",
        "",
    ]
    for mode, label in WHEELS:
        lines += [f"[Desktop Action {mode}]", f"Name={label}…", f"Icon={ICON_NAME}",
                  f"Exec={desktop_command()} --mode {mode} -- %F", ""]
    return "\n".join(lines)


def _file_manager_files() -> dict[Path, str]:
    files: dict[Path, str] = {}
    for mode, label in WHEELS:
        files[_nautilus_dir() / f"{CONFIG.APP_NAME} — {label}"] = _nautilus_script(mode)
        files[_nemo_dir() / f"open-tangerine-{mode}.nemo_action"] = _nemo_action(mode, label)
    files[_dolphin_file()] = _dolphin_menu()
    return files


def install_file_manager_actions() -> list[Path]:
    written = []
    for path, text in _file_manager_files().items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        # Nautilus only lists executable scripts; Plasma 6 requires it for service menus.
        path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IRUSR | stat.S_IWUSR)
        written.append(path)
    return written


def uninstall_file_manager_actions() -> None:
    for path in _file_manager_files():
        try:
            if MARKER in path.read_text(encoding="utf-8"):
                path.unlink()
        except OSError:
            pass


# ----------------------------------------------------------------- launcher
def launcher_path() -> Path:
    return _data_home() / "applications" / DESKTOP_ID


def is_launcher_installed() -> bool:
    return launcher_path().exists()


def install_launcher() -> Path:
    """App-menu entry (with right-click wheel shortcuts) + file-manager context menus."""
    install_icon()
    path = launcher_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_entry(f"{desktop_command()} %F"), encoding="utf-8")
    install_file_manager_actions()
    try:
        subprocess.run(["update-desktop-database", str(path.parent)], capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        pass
    return path


def uninstall_launcher() -> None:
    launcher_path().unlink(missing_ok=True)
    uninstall_file_manager_actions()


# ---------------------------------------------------------------- autostart
def autostart_path() -> Path:
    return _config_home() / "autostart" / DESKTOP_ID


def is_autostart_enabled() -> bool:
    return autostart_path().exists()


def set_autostart(enabled: bool) -> None:
    path = autostart_path()
    if enabled:
        install_icon()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_entry(desktop_command(), autostart=True), encoding="utf-8")
    else:
        path.unlink(missing_ok=True)

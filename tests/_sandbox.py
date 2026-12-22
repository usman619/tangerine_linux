"""Test isolation. Every test module imports this *before* anything from Qt or tangerine.

`python -m unittest discover tests` imports test files as top-level modules, so
tests/__init__.py does not run; that is why this lives in its own module.

- puts src/ on sys.path (no `pip install -e .` needed)
- renders offscreen so no windows appear on the desktop
  (set TANGERINE_TEST_VISIBLE=1 to watch them)
- points XDG config/data/cache and QSettings at a throwaway folder, so tests never
  touch real preferences, the app menu, autostart or the LibreOffice profile
"""
import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent.parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

if not os.environ.get("TANGERINE_TEST_VISIBLE"):
    os.environ["QT_QPA_PLATFORM"] = "offscreen"

SANDBOX = tempfile.mkdtemp(prefix="tangerine-tests-")
atexit.register(shutil.rmtree, SANDBOX, True)
for var, sub in (("XDG_CONFIG_HOME", "config"), ("XDG_DATA_HOME", "data"), ("XDG_CACHE_HOME", "cache")):
    os.environ[var] = os.path.join(SANDBOX, sub)

from PyQt6.QtCore import QSettings, qInstallMessageHandler  # noqa: E402

_default_handler = None


def _quiet(mode, context, message):  # the offscreen platform can't raise/position windows; that's fine
    if "This plugin does not support" in message:
        return
    if _default_handler is not None:
        _default_handler(mode, context, message)
    else:
        sys.stderr.write(message + "\n")


_default_handler = qInstallMessageHandler(_quiet)

for fmt in (QSettings.Format.NativeFormat, QSettings.Format.IniFormat):
    QSettings.setPath(fmt, QSettings.Scope.UserScope, os.path.join(SANDBOX, "settings"))

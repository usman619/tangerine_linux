import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _sandbox  # noqa: E402,F401  (offscreen + temp settings; must come before Qt)

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PyQt6.QtWidgets import QApplication

from tangerine.services import desktop_integration as di

app = QApplication.instance() or QApplication([])


class TestDesktopIntegration(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        patcher = mock.patch.dict(os.environ, {"XDG_DATA_HOME": str(root / "data"),
                                               "XDG_CONFIG_HOME": str(root / "config")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self._tmp.cleanup)
        self.data = root / "data"

    def test_install_and_remove(self):
        launcher = di.install_launcher()
        text = launcher.read_text()
        # A user-level MimeType= would make us the default app for types without one.
        self.assertNotIn("MimeType", text)
        self.assertIn("--summon convert", text)
        self.assertTrue((self.data / "icons/hicolor/256x256/apps/tangerine-linux.png").exists())

        scripts = sorted((self.data / "nautilus/scripts").iterdir())
        self.assertEqual(len(scripts), 3)
        self.assertTrue(all(os.access(s, os.X_OK) for s in scripts))
        self.assertEqual(len(list((self.data / "nemo/actions").glob("*.nemo_action"))), 3)
        self.assertIn("all/all", (self.data / "kio/servicemenus/open-tangerine.desktop").read_text())

        mine = self.data / "nautilus/scripts/My own script"
        mine.write_text("#!/bin/sh\n")
        di.uninstall_launcher()
        self.assertFalse(launcher.exists())
        self.assertEqual(list((self.data / "nautilus/scripts").iterdir()), [mine])  # theirs is kept

    @unittest.skipUnless(shutil.which("sh"), "needs /bin/sh")
    def test_nautilus_script_passes_odd_names_intact(self):
        with mock.patch.object(di, "launch_command", return_value="printf '%s|'"):
            script = di._nautilus_script("tools")
        path = Path(self._tmp.name) / "s.sh"
        path.write_text(script)
        names = ["/x/with space.png", "/x/star*.jpg", "/x/$HOME.pdf"]
        env = {**os.environ, "NAUTILUS_SCRIPT_SELECTED_FILE_PATHS": "\n".join(names) + "\n"}
        out = subprocess.run(["sh", str(path), "ignored"], env=env, capture_output=True, text=True).stdout
        self.assertEqual(out.split("|")[:-1], ["--mode", "tools", "--", *names])

    def test_exec_quoting(self):
        self.assertEqual(di._desktop_quote("/usr/bin/python3"), "/usr/bin/python3")
        self.assertEqual(di._desktop_quote("/home/a b/python"), '"/home/a b/python"')

    def test_autostart(self):
        di.set_autostart(True)
        self.assertTrue(di.is_autostart_enabled())
        self.assertIn("X-GNOME-Autostart-enabled=true", di.autostart_path().read_text())
        di.set_autostart(False)
        self.assertFalse(di.is_autostart_enabled())


if __name__ == "__main__":
    unittest.main()
